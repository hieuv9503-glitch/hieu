import re

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..models import Chunk, Document
from ..providers import get_embedder


async def retrieve(db: AsyncSession, query: str, k: int | None = None) -> list[dict]:
    """Hybrid search: vector (cosine) + full-text, hợp nhất bằng Reciprocal Rank Fusion."""
    k = k or settings.rag_top_k
    qvec = (await get_embedder().embed([query]))[0]
    dist = Chunk.embedding.cosine_distance(qvec)
    base = select(Chunk.id, Chunk.document_id, Chunk.content, Document.title).join(
        Document, Document.id == Chunk.document_id).where(Document.status == "ready")

    vec_rows = (await db.execute(
        base.add_columns((1 - dist).label("score")).order_by(dist).limit(k * 3))).all()

    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 1][:12]
    kw_rows = []
    if words:
        tsq = func.to_tsquery("simple", " | ".join(words))
        tsv = func.to_tsvector("simple", Chunk.content)
        kw_rows = (await db.execute(
            base.add_columns(func.ts_rank(tsv, tsq).label("score"))
            .where(tsv.op("@@")(tsq)).order_by(desc("score")).limit(k * 3))).all()

    vec_score = {r.id: float(r.score) for r in vec_rows}
    if not vec_score or max(vec_score.values()) < settings.rag_min_score:
        return []  # không đủ liên quan => AI phải nói "chưa có dữ liệu"

    fused: dict = {}
    for rows in (vec_rows, kw_rows):
        for rank, r in enumerate(rows):
            e = fused.setdefault(r.id, {"id": r.id, "document_id": r.document_id,
                                        "title": r.title, "content": r.content, "rrf": 0.0})
            e["rrf"] += 1.0 / (60 + rank)
    ranked = sorted(fused.values(), key=lambda e: e["rrf"], reverse=True)[:k]
    for e in ranked:
        e["score"] = vec_score.get(e["id"], 0.0)
    return ranked
