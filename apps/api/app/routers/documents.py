import re
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import storage
from ..core.config import settings
from ..core.db import get_db
from ..core.deps import require_admin
from ..models import Chunk, Document, User
from ..rag.ingest import ingest_document

router = APIRouter(prefix="/documents", tags=["documents"])
ALLOWED = {".pdf", ".docx", ".xlsx", ".txt", ".csv", ".md", ".png", ".jpg", ".jpeg", ".webp"}
MAGIC = {".pdf": b"%PDF", ".docx": b"PK", ".xlsx": b"PK", ".png": b"\x89PNG", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8"}


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^\w\s.-]", "_", name).strip()
    return re.sub(r"[\s]+", "_", cleaned)


def _out(d: Document):
    return {
        "id": str(d.id),
        "title": d.title,
        "source_type": d.source_type,
        "source_url": d.source_url,
        "status": d.status,
        "error": d.error,
        "chunk_count": d.chunk_count,
        "size": d.size,
        "version": d.version,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


@router.get("")
async def list_docs(q: str = "", db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    stmt = select(Document).order_by(Document.created_at.desc())
    if q:
        stmt = stmt.where(Document.title.ilike(f"%{q}%"))
    return [_out(d) for d in (await db.execute(stmt)).scalars()]


@router.post("", status_code=202)
async def upload(
    file: UploadFile,
    bg: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    orig_name = file.filename or "file.txt"
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(400, f"Định dạng không được hỗ trợ. Cho phép: {', '.join(sorted(ALLOWED))}")
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File vượt quá {settings.max_upload_mb}MB.")
    if ext in MAGIC and not data.startswith(MAGIC[ext]):
        raise HTTPException(400, "Nội dung file không khớp với phần mở rộng.")

    safe_name = _safe_filename(orig_name)
    key = f"{uuid.uuid4().hex[:8]}_{safe_name}"
    storage.save(key, data)

    doc = Document(
        title=orig_name,
        source_type="file",
        ext=ext,
        storage_key=key,
        size=len(data),
        uploaded_by=admin.id,
    )
    db.add(doc)
    await db.commit()
    bg.add_task(ingest_document, doc.id)
    return _out(doc)


@router.post("/sync", status_code=200)
async def sync_folder(
    _: User = Depends(require_admin),
):
    """Đồng bộ thủ công các file có trong thư mục lưu trữ tài liệu (documents) vào cơ sở dữ liệu."""
    from ..rag.sync import sync_documents_folder
    synced = await sync_documents_folder()
    return {
        "message": f"Đã đồng bộ {len(synced)} tài liệu từ thư mục.",
        "count": len(synced),
        "synced": synced,
    }


class UrlIn(BaseModel):
    url: str = Field(max_length=2000)
    title: str | None = None


@router.post("/url", status_code=202)
async def add_url(
    b: UrlIn,
    bg: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    doc = Document(title=b.title or b.url, source_type="url", source_url=b.url, uploaded_by=admin.id)
    db.add(doc)
    await db.commit()
    bg.add_task(ingest_document, doc.id)
    return _out(doc)


class TextIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=500_000)


@router.post("/text", status_code=202)
async def add_text(
    b: TextIn,
    bg: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    safe_title = _safe_filename(b.title)[:50]
    key = f"{uuid.uuid4().hex[:8]}_{safe_title}.txt"
    storage.save(key, b.content.encode())
    doc = Document(
        title=b.title,
        source_type="text",
        ext=".txt",
        storage_key=key,
        size=len(b.content),
        uploaded_by=admin.id,
    )
    db.add(doc)
    await db.commit()
    bg.add_task(ingest_document, doc.id)
    return _out(doc)


@router.post("/{doc_id}/reprocess", status_code=202)
async def reprocess(
    doc_id: uuid.UUID,
    bg: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    doc = await db.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Không tìm thấy tài liệu.")
    doc.version += 1
    doc.status = "pending"
    await db.commit()
    bg.add_task(ingest_document, doc.id)
    return _out(doc)


@router.get("/{doc_id}/chunks")
async def chunks(doc_id: uuid.UUID, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    rows = (await db.execute(
        select(Chunk.idx, Chunk.content, Chunk.token_count)
        .where(Chunk.document_id == doc_id)
        .order_by(Chunk.idx)
    )).all()
    return [{"idx": r.idx, "content": r.content, "tokens": r.token_count} for r in rows]


@router.delete("/{doc_id}", status_code=204)
async def delete(doc_id: uuid.UUID, db: AsyncSession = Depends(get_db), _: User = Depends(require_admin)):
    doc = await db.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Không tìm thấy tài liệu.")
    storage.delete(doc.storage_key)
    await db.delete(doc)
    await db.commit()
