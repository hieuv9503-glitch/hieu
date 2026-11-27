import time
import uuid
from collections import defaultdict, deque

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import User
from .config import settings
from .db import get_db
from .security import decode_token

bearer = HTTPBearer(auto_error=False)
_hits: dict[str, deque] = defaultdict(deque)


def rate_limit(key: str):
    """Sliding window trong bộ nhớ (1 process). Khi chạy nhiều instance, chuyển sang Redis."""
    now = time.monotonic()
    q = _hits[key]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= settings.rate_limit_per_min:
        raise HTTPException(429, "Bạn thao tác quá nhanh, vui lòng thử lại sau ít phút.")
    q.append(now)


async def current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    payload = decode_token(cred.credentials) if cred else None
    if not payload:
        raise HTTPException(401, "Chưa đăng nhập hoặc phiên hết hạn.")
    user = await db.get(User, uuid.UUID(payload["sub"]))
    if not user:
        raise HTTPException(401, "Tài khoản không tồn tại.")
    rate_limit(str(user.id))
    return user


async def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Chỉ quản trị viên mới có quyền này.")
    return user
