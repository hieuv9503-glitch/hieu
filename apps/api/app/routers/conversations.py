import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.db import SessionLocal, get_db
from ..core.deps import current_user
from ..models import Conversation, Message, User
from ..orchestrator.chat import run_chat
from ..orchestrator.sentences import speakable
from ..providers import get_tts
from ..providers.base import ProviderError

router = APIRouter(tags=["conversations"])


async def _own(db: AsyncSession, cid: uuid.UUID, user: User) -> Conversation:
    c = await db.get(Conversation, cid)
    if not c:
        raise HTTPException(404, "Không tìm thấy cuộc trò chuyện.")
    return c


@router.get("/conversations")
async def list_convs(db: AsyncSession = Depends(get_db), u: User = Depends(current_user)):
    rows = (await db.execute(select(Conversation)
                             .order_by(Conversation.updated_at.desc()))).scalars()
    return [{"id": str(c.id), "title": c.title} for c in rows]


@router.post("/conversations", status_code=201)
async def create_conv(db: AsyncSession = Depends(get_db), u: User = Depends(current_user)):
    c = Conversation(user_id=u.id)
    db.add(c)
    await db.commit()
    return {"id": str(c.id), "title": c.title}


class Rename(BaseModel):
    title: str = Field(min_length=1, max_length=200)


@router.patch("/conversations/{cid}")
async def rename(cid: uuid.UUID, b: Rename, db: AsyncSession = Depends(get_db), u: User = Depends(current_user)):
    c = await _own(db, cid, u)
    c.title = b.title
    await db.commit()
    return {"id": str(c.id), "title": c.title}


@router.delete("/conversations/{cid}", status_code=204)
async def delete_conv(cid: uuid.UUID, db: AsyncSession = Depends(get_db), u: User = Depends(current_user)):
    await db.delete(await _own(db, cid, u))
    await db.commit()


@router.get("/conversations/{cid}/messages")
async def messages(cid: uuid.UUID, db: AsyncSession = Depends(get_db), u: User = Depends(current_user)):
    await _own(db, cid, u)
    rows = (await db.execute(select(Message).where(Message.conversation_id == cid)
                             .order_by(Message.created_at))).scalars()
    return [{"id": str(m.id), "role": m.role, "content": m.content, "citations": m.citations} for m in rows]


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/chat/{cid}")
async def chat(cid: uuid.UUID, b: ChatIn, db: AsyncSession = Depends(get_db), u: User = Depends(current_user)):
    await _own(db, cid, u)
    uid = u.id

    async def gen():
        async with SessionLocal() as s:  # session riêng vì response chạy sau khi dependency đã đóng
            try:
                async for ev in run_chat(s, uid, cid, b.text):
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            except ProviderError as e:
                yield f"data: {json.dumps({'type': 'error', 'message': str(e)}, ensure_ascii=False)}\n\n"
            except Exception:  # noqa: BLE001
                yield f"data: {json.dumps({'type': 'error', 'message': 'Đã xảy ra lỗi hệ thống.'})}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    voice: str | None = None
    speed: float | None = 1.0


@router.post("/tts")
async def tts_endpoint(b: TTSIn):
    """Tổng hợp giọng nói (Edge-TTS) cho văn bản từ client bất kỳ."""
    tts = get_tts()
    clean = speakable(b.text)
    if not clean:
        raise HTTPException(400, "Văn bản rỗng hoặc không có nội dung phát âm.")
    audio_bytes, mime = await tts.synthesize(clean, b.voice or "", b.speed or 1.0)
    if not audio_bytes:
        raise HTTPException(500, "Không thể tổng hợp giọng nói.")
    return Response(content=audio_bytes, media_type=mime)

