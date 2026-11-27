import asyncio
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..models import DEFAULT_TITLE, AIProfile, Conversation, Message, UsageLog
from ..providers import get_llm
from ..rag.prompt import build_messages
from ..rag.retrieve import retrieve


def approx_tokens(s: str) -> int:
    return max(1, len(s) // 4)


async def get_active_profile(db: AsyncSession) -> AIProfile:
    p = (await db.execute(select(AIProfile).where(AIProfile.is_active))).scalars().first()
    if not p:
        p = AIProfile()
        db.add(p)
        await db.commit()
    elif p.voice in {"nova", "alloy", "echo", "fable", "onyx", "shimmer"} or "-" not in p.voice:
        # Tự động cập nhật voice OpenAI cũ sang giọng tiếng Việt chuẩn của Edge-TTS
        p.voice = settings.tts_voice or "vi-VN-HoaiMyNeural"
        await db.commit()
    return p


async def run_chat(db: AsyncSession, user_id: uuid.UUID, conv_id: uuid.UUID, text: str, voice: bool = False):
    """Điều phối một lượt hội thoại: RAG -> LLM stream -> lưu DB. Yield các sự kiện dict."""
    profile = await get_active_profile(db)
    conv = await db.get(Conversation, conv_id)
    rows = (await db.execute(
        select(Message).where(Message.conversation_id == conv_id)
        .order_by(Message.created_at.desc()).limit(settings.history_turns * 2))).scalars().all()
    history = [{"role": m.role, "content": m.content} for m in reversed(rows)]

    contexts = await retrieve(db, text)
    db.add(Message(conversation_id=conv_id, role="user", content=text, tokens_in=approx_tokens(text)))
    if conv.title == DEFAULT_TITLE:
        conv.title = text[:60]
        yield {"type": "title", "id": str(conv_id), "title": conv.title}
    await db.commit()

    cites = [{"n": i + 1, "document_id": str(c["document_id"]), "title": c["title"],
              "snippet": c["content"][:200]} for i, c in enumerate(contexts)]
    yield {"type": "citations", "items": cites}

    messages = build_messages(profile, history, text, contexts, voice)
    full, interrupted = "", False
    try:
        async for tok in get_llm().stream(messages, temperature=profile.temperature,
                                          max_tokens=2048 if voice else 4096):
            full += tok
            yield {"type": "token", "text": tok}
    except asyncio.CancelledError:
        interrupted = True
        raise
    finally:
        if full:
            tin = sum(approx_tokens(m["content"]) for m in messages)
            db.add(Message(conversation_id=conv_id, role="assistant", content=full, citations=cites,
                           interrupted=interrupted, tokens_in=tin, tokens_out=approx_tokens(full)))
            db.add(UsageLog(user_id=user_id, kind="chat", units=tin + approx_tokens(full)))
            await db.commit()
    yield {"type": "done"}
