import asyncio
import logging
from pathlib import Path
from sqlalchemy import select

from ..core import storage
from ..core.db import SessionLocal
from ..models import Document
from .ingest import ingest_document

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".txt", ".csv", ".md", ".png", ".jpg", ".jpeg", ".webp"}


async def sync_documents_folder() -> list[str]:
    """Quét thư mục documents/ và tự động nạp những file mới vào DB và pgvector."""
    files = storage.list_files()
    if not files:
        return []

    new_doc_ids = []
    synced_names = []

    async with SessionLocal() as db:
        existing_keys = set(filter(None, (await db.execute(select(Document.storage_key))).scalars().all()))

        for f in files:
            if f.name in existing_keys:
                continue
            ext = f.suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                continue

            doc = Document(
                title=f.name,
                source_type="file",
                ext=ext,
                storage_key=f.name,
                size=f.stat().st_size,
            )
            db.add(doc)
            await db.commit()
            new_doc_ids.append(doc.id)
            synced_names.append(f.name)

    if new_doc_ids:
        logger.info("Phát hiện %d tài liệu mới trong thư mục documents: %s", len(new_doc_ids), synced_names)
        for doc_id in new_doc_ids:
            asyncio.create_task(ingest_document(doc_id))

    return synced_names


async def watch_documents_folder(interval_seconds: int = 5):
    """Tiến trình chạy nền: tự động kiểm tra thư mục documents/ định kỳ để ingest file mới."""
    logger.info("Bắt đầu tiến trình tự động theo dõi thư mục documents/ (chu kỳ %ds)", interval_seconds)
    while True:
        try:
            await sync_documents_folder()
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error("Lỗi khi quét thư mục documents/: %s", e)
        await asyncio.sleep(interval_seconds)
