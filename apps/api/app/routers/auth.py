from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..core.db import get_db
from ..core.deps import current_user, rate_limit
from ..core.security import create_token, hash_password, verify_password
from ..models import User

router = APIRouter(prefix="/auth", tags=["auth"])


class Creds(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


def _out(u: User):
    return {"token": create_token(str(u.id), u.role),
            "user": {"id": str(u.id), "email": u.email, "role": u.role}}


@router.post("/register")
async def register(c: Creds, db: AsyncSession = Depends(get_db)):
    rate_limit(f"reg:{c.email}")
    count = await db.scalar(select(func.count()).select_from(User))
    if count and not settings.allow_registration:
        raise HTTPException(403, "Đăng ký đang bị tắt.")
    if await db.scalar(select(User).where(User.email == c.email.lower())):
        raise HTTPException(409, "Email đã được sử dụng.")
    u = User(email=c.email.lower(), password_hash=hash_password(c.password),
             role="admin" if not count else "user")  # người đầu tiên là Admin
    db.add(u)
    await db.commit()
    return _out(u)


@router.post("/login")
async def login(c: Creds, db: AsyncSession = Depends(get_db)):
    rate_limit(f"login:{c.email}")
    u = await db.scalar(select(User).where(User.email == c.email.lower()))
    if not u or not verify_password(c.password, u.password_hash):
        raise HTTPException(401, "Sai email hoặc mật khẩu.")
    return _out(u)


@router.get("/me")
async def me(u: User = Depends(current_user)):
    return {"id": str(u.id), "email": u.email, "role": u.role}
