import asyncio
from contextlib import asynccontextmanager
import logging

# Thiết lập log mức INFO chi tiết cho toàn bộ ứng dụng
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("app.main")

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .core.config import settings
from .core.db import SessionLocal, init_db
from .orchestrator.chat import get_active_profile
from .rag.sync import watch_documents_folder
from .routers import admin, auth, conversations, documents, ws


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    async with SessionLocal() as db:
        await get_active_profile(db)  # seed profile mặc định
        from .core.deps import get_or_create_default_user
        await get_or_create_default_user(db)  # khởi tạo user mặc định cho chế độ không cần đăng nhập

    # Tự động theo dõi thư mục documents/: cứ đưa file vào là tự động ingest
    watcher = asyncio.create_task(watch_documents_folder(interval_seconds=5))
    try:
        yield
    finally:
        watcher.cancel()
        try:
            await watcher
        except (asyncio.CancelledError, Exception):
            pass


app = FastAPI(title="Voice AI Assistant", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://.*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
for r in (auth.router, documents.router, conversations.router, admin.router, ws.router):
    app.include_router(r)


@app.get("/health")
async def health():
    return {"ok": True, "provider": settings.provider}
