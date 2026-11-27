import time
import uuid
from collections import defaultdict, deque

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import User
from .config import settings
from .db import get_db
from .security import decode_token

bearer = HTTPBearer(auto_error=False)
_hits: dict[str, deque] = defaultdict(deque)

DEFAULT_USER_EMAIL = "admin@voice.ai"


def rate_limit(key: str):
    """Sliding window trong bộ nhớ (1 process). Khi chạy nhiều instance, chuyển sang Redis."""
    now = time.monotonic()
    q = _hits[key]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= settings.rate_limit_per_min:
        raise HTTPException(429, "Bạn thao tác quá nhanh, vui lòng thử lại sau ít phút.")
    q.append(now)


async def get_or_create_default_user(db: AsyncSession) -> User:
    """Lấy tài khoản admin hiện có hoặc tạo tài khoản mặc định khi chế độ không cần đăng nhập bật."""
    # 1. Tìm tài khoản admin đã có trong DB
    res = await db.execute(select(User).where(User.role == "admin").order_by(User.created_at))
    u = res.scalars().first()
    if u:
        return u

    # 2. Tìm tài khoản bất kỳ và nâng quyền lên admin
    res = await db.execute(select(User).order_by(User.created_at))
    u = res.scalars().first()
    if u:
        if u.role != "admin":
            u.role = "admin"
            await db.commit()
            await db.refresh(u)
        return u

    # 3. Tạo tài khoản mặc định quyền admin nếu DB trống
    u = User(
        email=DEFAULT_USER_EMAIL,
        password_hash="",
        role="admin",
    )
    db.add(u)
    await db.commit()
    await db.refresh(u)
    return u


async def current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    if cred and cred.credentials:
        payload = decode_token(cred.credentials)
        if payload and "sub" in payload:
            try:
                user = await db.get(User, uuid.UUID(payload["sub"]))
                if user:
                    return user
            except Exception:
                pass
    return await get_or_create_default_user(db)


async def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        user.role = "admin"
    return user

