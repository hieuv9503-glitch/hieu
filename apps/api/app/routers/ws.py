"""WebSocket voice pipeline: audio -> STT -> RAG+LLM (stream) -> TTS (từng câu) -> audio.

Client -> server:
  JSON  {"type":"config","conversation_id"?,"mime","language"?}   cấu hình phiên
  BYTES audio của một lượt nói (client tự phát hiện hết câu bằng VAD)
  JSON  {"type":"text","text"}                                     nhập văn bản
  JSON  {"type":"interrupt"}                                       ngắt lời AI (barge-in)
Server -> client:
  status(thinking|speaking|idle), conversation, title, transcript, citations, token, done, error,
  tts_fallback{text}  (khi provider không có TTS), và BYTES audio cho từng câu.
"""
import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..core.db import SessionLocal
from ..core.deps import rate_limit
from ..core.security import decode_token
from ..models import Conversation, User
from ..orchestrator.chat import get_active_profile, run_chat
from ..orchestrator.sentences import SentenceBuffer, speakable
from ..providers import get_stt, get_tts
from ..providers.base import ProviderError

router = APIRouter()
MAX_AUDIO = 5 * 1024 * 1024
logger = logging.getLogger(__name__)


async def _turn(ws: WebSocket, user_id: uuid.UUID, st: dict, audio: bytes | None, text: str | None):
    tts_task = None
    queue: asyncio.Queue = asyncio.Queue()
    st["state"] = "thinking"
    try:
        async with SessionLocal() as db:
            profile = await get_active_profile(db)
            if audio is not None:
                await ws.send_json({"type": "status", "value": "thinking"})
                logger.info("[WS] Nhận audio %d bytes từ client (mime=%s), bắt đầu STT...", len(audio), st.get("mime"))
                text = await get_stt().transcribe(audio, st["mime"], st.get("language"))
            text = (text or "").strip()
            if not text:
                st["state"] = "idle"
                logger.warning("[WS] STT không có chữ hoặc audio rỗng (%d bytes), gửi thông báo tới client.", len(audio) if audio else 0)
                await ws.send_json({
                    "type": "notice",
                    "message": "Không nghe rõ giọng nói (audio quá nhỏ hoặc chỉ có tiếng ồn). Bạn hãy thử nói to hơn hoặc để gần micro hơn nhé.",
                })
                await ws.send_json({"type": "status", "value": "idle"})
                return

            logger.info("[WS] Người dùng nói: '%s'", text)
            await ws.send_json({"type": "transcript", "text": text})
            await ws.send_json({"type": "status", "value": "thinking"})

            conv = await db.get(Conversation, st["conv"]) if st.get("conv") else None
            if not conv or conv.user_id != user_id:
                conv = Conversation(user_id=user_id)
                db.add(conv)
                await db.commit()
                st["conv"] = conv.id
                await ws.send_json({"type": "conversation", "id": str(conv.id)})

            voice = st.get("voice") or profile.voice
            speed = st.get("speed") or profile.speed

            async def speaker():
                tts = get_tts()
                started = False
                while (s := await queue.get()) is not None:
                    clean = speakable(s)
                    if not clean:
                        continue
                    if not started:
                        st["state"] = "speaking"
                        await ws.send_json({"type": "status", "value": "speaking"})
                        started = True
                    audio_bytes, mime = await tts.synthesize(clean, voice, speed)
                    if audio_bytes:
                        await ws.send_bytes(audio_bytes)
                    else:
                        await ws.send_json({"type": "tts_fallback", "text": clean})

            tts_task = asyncio.create_task(speaker())
            sb = SentenceBuffer()
            async for ev in run_chat(db, user_id, conv.id, text, voice=True):
                await ws.send_json(ev)
                if ev["type"] == "token":
                    for sent in sb.push(ev["text"]):
                        queue.put_nowait(sent)
            for sent in sb.flush():
                queue.put_nowait(sent)
            queue.put_nowait(None)
            await tts_task
            st["state"] = "idle"
            await ws.send_json({"type": "status", "value": "idle"})
    except asyncio.CancelledError:
        st["state"] = "idle"
        raise
    except ProviderError as e:
        st["state"] = "idle"
        logger.warning("Provider error trong voice turn: %s", e)
        await ws.send_json({"type": "error", "message": str(e)})
        await ws.send_json({"type": "status", "value": "idle"})
    except WebSocketDisconnect:
        st["state"] = "idle"
    except Exception as e:  # noqa: BLE001
        st["state"] = "idle"
        logger.exception("Lỗi không mong muốn trong voice turn: %s", e)
        try:
            await ws.send_json({"type": "error", "message": f"Lỗi hệ thống: {str(e)}"})
            await ws.send_json({"type": "status", "value": "idle"})
        except Exception:  # noqa: BLE001
            pass
    finally:
        st["state"] = "idle"
        if tts_task and not tts_task.done():
            tts_task.cancel()


@router.websocket("/ws/voice")
async def voice_ws(ws: WebSocket, token: str = ""):
    user_id = None
    if token:
        payload = decode_token(token)
        if payload and "sub" in payload:
            try:
                user_id = uuid.UUID(payload["sub"])
            except Exception:
                pass

    async with SessionLocal() as db:
        user = None
        if user_id:
            user = await db.get(User, user_id)
        if not user:
            from ..core.deps import get_or_create_default_user
            user = await get_or_create_default_user(db)
        user_id = user.id

    await ws.accept()
    st: dict = {"mime": "audio/webm", "conv": None}
    task: asyncio.Task | None = None

    async def cancel():
        nonlocal task
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    try:
        logger.info("[WS] Client kết nối thành công: user_id=%s", user_id)
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                logger.info("[WS] Client đã ngắt kết nối: user_id=%s", user_id)
                break
            if msg.get("bytes") is not None:
                audio_len = len(msg["bytes"])
                logger.info("[WS] Nhận gói âm thanh từ client: %d bytes", audio_len)
                if audio_len < 500:
                    logger.warning("[WS] Audio quá nhỏ (%d bytes), bỏ qua", audio_len)
                    await ws.send_json({
                        "type": "notice",
                        "message": "Đoạn thu âm quá ngắn. Bạn vui lòng giữ nói dài hơn một chút.",
                    })
                    continue
                if audio_len > MAX_AUDIO:
                    logger.warning("[WS] Audio vượt quá giới hạn (%d bytes)", audio_len)
                    await ws.send_json({"type": "error", "message": "Đoạn ghi âm quá dài."})
                    continue
                rate_limit(f"ws:{user_id}")
                await cancel()
                task = asyncio.create_task(_turn(ws, user_id, st, msg["bytes"], None))
            elif msg.get("text"):
                d = json.loads(msg["text"])
                t = d.get("type")
                if t == "config":
                    st["mime"] = d.get("mime") or st["mime"]
                    st["language"] = d.get("language")
                    st["voice"], st["speed"] = d.get("voice"), d.get("speed")
                    cid = d.get("conversation_id")
                    st["conv"] = uuid.UUID(cid) if cid else None
                    logger.info("[WS] Cấu hình phiên: mime=%s, lang=%s, voice=%s, conv=%s",
                                st["mime"], st["language"], st["voice"], st["conv"])
                elif t == "interrupt":
                    if st.get("state") == "speaking":
                        logger.info("[WS] Người dùng ngắt lời AI khi đang phát loa (barge-in)")
                        await cancel()
                        st["state"] = "idle"
                        await ws.send_json({"type": "status", "value": "idle"})
                    else:
                        logger.info("[WS] Bỏ qua interrupt vì AI chưa phát loa (state=%s)", st.get("state", "idle"))
                elif t == "text":
                    rate_limit(f"ws:{user_id}")
                    await cancel()
                    logger.info("[WS] Nhận văn bản: '%s'", d.get("text", "")[:100])
                    task = asyncio.create_task(_turn(ws, user_id, st, None, d.get("text", "")[:4000]))
    except WebSocketDisconnect:
        pass
    finally:
        await cancel()
