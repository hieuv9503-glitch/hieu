from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .core.config import settings
from .core.db import SessionLocal, init_db
from .orchestrator.chat import get_active_profile
from .routers import admin, auth, conversations, documents, ws


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    async with SessionLocal() as db:
        await get_active_profile(db)  # seed profile mặc định
    yield


app = FastAPI(title="Voice AI Assistant", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
for r in (auth.router, documents.router, conversations.router, admin.router, ws.router):
    app.include_router(r)


@app.get("/health")
async def health():
    return {"ok": True, "provider": settings.provider}
