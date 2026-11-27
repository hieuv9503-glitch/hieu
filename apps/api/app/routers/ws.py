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


async def _turn(ws: WebSocket, user_id: uuid.UUID, st: dict, audio: bytes | None, text: str | None):
    tts_task = None
    queue: asyncio.Queue = asyncio.Queue()
    try:
        async with SessionLocal() as db:
            profile = await get_active_profile(db)
            if audio is not None:
                await ws.send_json({"type": "status", "value": "thinking"})
                text = await get_stt().transcribe(audio, st["mime"], st.get("language"))
            text = (text or "").strip()
            if not text:
                await ws.send_json({"type": "status", "value": "idle"})
                return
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
            await ws.send_json({"type": "status", "value": "idle"})
    except asyncio.CancelledError:
        raise
    except ProviderError as e:
        await ws.send_json({"type": "error", "message": str(e)})
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        try:
            await ws.send_json({"type": "error", "message": "Đã xảy ra lỗi hệ thống."})
        except Exception:  # noqa: BLE001
            pass
    finally:
        if tts_task and not tts_task.done():
            tts_task.cancel()


@router.websocket("/ws/voice")
async def voice_ws(ws: WebSocket, token: str = ""):
    payload = decode_token(token)
    if not payload:
        await ws.close(code=4401)
        return
    user_id = uuid.UUID(payload["sub"])
    async with SessionLocal() as db:
        if not await db.get(User, user_id):
            await ws.close(code=4401)
            return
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
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes") is not None:
                if len(msg["bytes"]) > MAX_AUDIO:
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
                elif t == "interrupt":
                    await cancel()
                    await ws.send_json({"type": "status", "value": "idle"})
                elif t == "text":
                    rate_limit(f"ws:{user_id}")
                    await cancel()
                    task = asyncio.create_task(_turn(ws, user_id, st, None, d.get("text", "")[:4000]))
    except WebSocketDisconnect:
        pass
    finally:
        await cancel()
