import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..core.db import get_db
from ..core.deps import require_admin
from ..models import AIProfile, Conversation, Document, Message, UsageLog, User
from ..orchestrator.chat import get_active_profile

router = APIRouter(prefix="/admin", tags=["admin"])


class ProfileIn(BaseModel):
    name: str = Field(max_length=100)
    role: str = Field(max_length=300)
    personality: str
    style: str
    language: str = Field(max_length=50)
    verbosity: str = Field(pattern="^(short|medium|long)$")
    system_prompt: str = Field(default="", max_length=8000)
    allowed_topics: str = ""
    blocked_topics: str = ""
    voice: str = Field(max_length=50)
    speed: float = Field(ge=0.5, le=2.0)
    temperature: float = Field(ge=0, le=1.5)


def _p(p: AIProfile):
    return {k: getattr(p, k) for k in ProfileIn.model_fields}


@router.get("/profile")
async def get_profile(db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    return _p(await get_active_profile(db))


@router.put("/profile")
async def put_profile(b: ProfileIn, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    p = await get_active_profile(db)
    for k, v in b.model_dump().items():
        setattr(p, k, v)
    await db.commit()
    return _p(p)


@router.get("/stats")
async def stats(db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    n = lambda m: db.scalar(select(func.count()).select_from(m))  # noqa: E731
    tokens = await db.scalar(select(func.coalesce(func.sum(UsageLog.units), 0)).where(UsageLog.kind == "chat"))
    return {
        "users": await n(User),
        "documents": await n(Document),
        "conversations": await n(Conversation),
        "messages": await n(Message),
        "tokens_estimated": int(tokens),
        "provider": settings.provider,
        "llm_model": settings.llm_model,
        "whisper_model": settings.stt_model,
        "embedding_model": settings.embedding_model,
        "embedding_fallback_model": settings.embedding_fallback_model,
    }


@router.get("/users")
async def users(db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    rows = (await db.execute(select(User).order_by(User.created_at))).scalars()
    return [{"id": str(u.id), "email": u.email, "role": u.role} for u in rows]


class RoleIn(BaseModel):
    role: str = Field(pattern="^(admin|user)$")


@router.patch("/users/{uid}")
async def set_role(uid: uuid.UUID, b: RoleIn, db: AsyncSession = Depends(get_db), me: User = Depends(require_admin)):
    u = await db.get(User, uid)
    if not u or u.id == me.id:
        raise HTTPException(400, "Không thể thay đổi tài khoản này.")
    u.role = b.role
    await db.commit()
    return {"id": str(u.id), "role": u.role}


@router.delete("/users/{uid}", status_code=204)
async def delete_user(uid: uuid.UUID, db: AsyncSession = Depends(get_db), me: User = Depends(require_admin)):
    """Xóa người dùng và toàn bộ hội thoại của họ (cascade)."""
    u = await db.get(User, uid)
    if not u or u.id == me.id:
        raise HTTPException(400, "Không thể xóa tài khoản này.")
    await db.execute(delete(UsageLog).where(UsageLog.user_id == uid))
    await db.delete(u)
    await db.commit()
