import asyncio
import time
from sqlalchemy import select, update
from app.core.db import SessionLocal
from app.models import Chunk
from app.providers.nemotron_provider import NemotronEmbedding

async def reembed_all():
    embedder = NemotronEmbedding()
    start_time = time.time()
    
    async with SessionLocal() as db:
        result = await db.execute(select(Chunk.id, Chunk.content))
        chunks = result.all()
        total = len(chunks)
        print(f"Bắt đầu tính embedding cho {total} chunks...")
        
        batch_size = 64
        updated = 0
        
        for i in range(0, total, batch_size):
            batch = chunks[i:i + batch_size]
            texts = [c.content for c in batch]
            vecs = await embedder.embed(texts)
            
            for c, vec in zip(batch, vecs):
                await db.execute(
                    update(Chunk).where(Chunk.id == c.id).values(embedding=vec)
                )
            await db.commit()
            updated += len(batch)
            elapsed = time.time() - start_time
            print(f"Đã xử lý {updated}/{total} chunks ({updated/total*100:.1f}%) trong {elapsed:.1f}s")
            
    print(f"Hoàn thành toàn bộ {total} chunks trong {time.time() - start_time:.1f}s!")

if __name__ == "__main__":
    asyncio.run(reembed_all())
