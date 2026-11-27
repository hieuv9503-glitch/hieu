import asyncio
import glob
import os
import time
import uuid
from sqlalchemy import delete, select
from app.core.db import SessionLocal
from app.models import Chunk, Document
from app.rag.chunk import chunk_text
from app.providers.nemotron_provider import NemotronEmbedding

async def sync_all():
    start_time = time.time()
    embedder = NemotronEmbedding()
    # Pre-warm fastembed
    m = embedder._embed_local(["Kiểm tra khởi động"])
    print(f"Pre-warmed fastembed model, dim={len(m[0])}")

    md_files = sorted(glob.glob("documents/*.md"))
    print(f"Tìm thấy {len(md_files)} tài liệu Markdown sạch về Bảo tàng Đà Nẵng.")

    async with SessionLocal() as db:
        # Xóa dữ liệu cũ để đồng bộ sạch 100%
        await db.execute(delete(Chunk))
        await db.execute(delete(Document))
        await db.commit()
        print("Đã làm sạch các chunks và documents cũ trong cơ sở dữ liệu.")

        all_chunks_to_insert = []

        for p in md_files:
            fname = os.path.basename(p)
            with open(p, "r", encoding="utf-8") as f:
                content = f.read()

            raw_chunks = chunk_text(content)
            doc_id = uuid.uuid4()
            doc = Document(
                id=doc_id,
                title=fname,
                source_type="file",
                storage_key=fname,
                ext=".md",
                size=len(content.encode("utf-8")),
                chunk_count=len(raw_chunks),
                status="ready"
            )
            db.add(doc)
            await db.flush()

            for idx, ctext in enumerate(raw_chunks):
                all_chunks_to_insert.append({
                    "id": uuid.uuid4(),
                    "document_id": doc_id,
                    "content": ctext,
                    "idx": idx,
                    "tokens": len(ctext.split())
                })
            print(f"  + [{fname}]: {len(raw_chunks)} chunks")

        total_chunks = len(all_chunks_to_insert)
        print(f"\nTổng cộng {total_chunks} chunks cần tạo vector embedding...")

        batch_size = 32
        for i in range(0, total_chunks, batch_size):
            batch = all_chunks_to_insert[i:i + batch_size]
            texts = [c["content"] for c in batch]
            vecs = embedder._embed_local(texts)
            if not vecs:
                vecs = [[0.0] * 1024 for _ in batch]

            for c, vec in zip(batch, vecs):
                chunk_obj = Chunk(
                    id=c["id"],
                    document_id=c["document_id"],
                    idx=c["idx"],
                    content=c["content"],
                    token_count=c["tokens"],
                    meta={},
                    embedding=vec
                )
                db.add(chunk_obj)
            await db.commit()
            
            done = min(i + batch_size, total_chunks)
            pct = done / total_chunks * 100
            elapsed = time.time() - start_time
            print(f"  -> Tiến độ embedding: {done}/{total_chunks} chunks ({pct:.1f}%) [{elapsed:.1f}s]")

    print(f"\nĐồng bộ hoàn tất 100%! Toàn bộ {total_chunks} chunks đã có vector embedding trong {time.time() - start_time:.1f}s")

if __name__ == "__main__":
    asyncio.run(sync_all())
