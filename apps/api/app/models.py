import datetime as dt
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from .core.config import settings
from .core.db import Base

DEFAULT_TITLE = "Cuộc trò chuyện mới"


def _id():
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _now():
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user")  # admin | user
    created_at: Mapped[dt.datetime] = _now()


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = _id()
    title: Mapped[str] = mapped_column(String(500))
    source_type: Mapped[str] = mapped_column(String(20))  # file | url | text
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ext: Mapped[str | None] = mapped_column(String(10), nullable=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|processing|ready|failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[dt.datetime] = _now()


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[uuid.UUID] = _id()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    idx: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict)
    embedding = mapped_column(Vector(settings.embedding_dim))


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default=DEFAULT_TITLE)
    created_at: Mapped[dt.datetime] = _now()
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[uuid.UUID] = _id()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    interrupted: Mapped[bool] = mapped_column(Boolean, default=False)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)   # ước tính
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)  # ước tính
    created_at: Mapped[dt.datetime] = _now()


class AIProfile(Base):
    __tablename__ = "ai_profiles"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(100), default="Mai")
    role: Mapped[str] = mapped_column(String(300), default="trợ lý AI hỗ trợ khách hàng")
    personality: Mapped[str] = mapped_column(Text, default="thân thiện, thông minh, kiên nhẫn")
    style: Mapped[str] = mapped_column(Text, default="tự nhiên như đang nói chuyện, đôi khi hỏi lại để hiểu rõ nhu cầu")
    language: Mapped[str] = mapped_column(String(50), default="Tiếng Việt")
    verbosity: Mapped[str] = mapped_column(String(10), default="short")  # short|medium|long
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    allowed_topics: Mapped[str] = mapped_column(Text, default="")
    blocked_topics: Mapped[str] = mapped_column(Text, default="")
    voice: Mapped[str] = mapped_column(String(50), default="vi-VN-HoaiMyNeural")
    speed: Mapped[float] = mapped_column(Float, default=1.0)
    temperature: Mapped[float] = mapped_column(Float, default=0.4)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class UsageLog(Base):
    __tablename__ = "usage_logs"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))  # chat|stt|tts|embedding
    units: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[dt.datetime] = _now()
