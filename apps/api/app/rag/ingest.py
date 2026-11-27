import asyncio
import uuid

from sqlalchemy import delete

from ..core import storage
from ..core.db import SessionLocal
from ..models import Chunk, Document
from ..providers import get_embedder
from .chunk import chunk_text
from .extract import extract_file, extract_url


def _load_text(doc: Document) -> str:
    if doc.source_type == "url":
        return extract_url(doc.source_url)
    return extract_file(storage.path(doc.storage_key), doc.ext or ".txt")


async def ingest_document(doc_id: uuid.UUID) -> None:
    """Chạy nền: trích xuất -> làm sạch -> chia đoạn -> embedding -> lưu pgvector."""
    async with SessionLocal() as db:
        doc = await db.get(Document, doc_id)
        if not doc:
            return
        try:
            doc.status, doc.error = "processing", None
            await db.commit()
            text = await asyncio.to_thread(_load_text, doc)
            if not text.strip():
                raise ValueError("Không trích xuất được nội dung văn bản từ tài liệu")
            parts = chunk_text(text)
            await db.execute(delete(Chunk).where(Chunk.document_id == doc.id))
            emb = get_embedder()
            for i in range(0, len(parts), 64):
                batch = parts[i:i + 64]
                vecs = await emb.embed(batch)
                db.add_all([
                    Chunk(document_id=doc.id, idx=i + k, content=c,
                          token_count=len(c) // 4, embedding=v, meta={"title": doc.title})
                    for k, (c, v) in enumerate(zip(batch, vecs))
                ])
            doc.status, doc.chunk_count = "ready", len(parts)
            await db.commit()
        except Exception as e:  # noqa: BLE001
            await db.rollback()
            doc = await db.get(Document, doc_id)
            doc.status, doc.error = "failed", str(e)[:500]
            await db.commit()
