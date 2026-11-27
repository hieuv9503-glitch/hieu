import logging
import math
import re

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import settings
from ..models import Chunk, Document
from ..providers import get_embedder

logger = logging.getLogger(__name__)


async def retrieve(db: AsyncSession, query: str, k: int | None = None) -> list[dict]:
    """Hybrid search: vector (cosine) + full-text, hợp nhất bằng Reciprocal Rank Fusion.
    Có cơ chế tự phục hồi nếu vector embedding tạm thời gặp lỗi hoặc chạm giới hạn."""
    k = k or settings.rag_top_k
    base = select(Chunk.id, Chunk.document_id, Chunk.content, Document.title).join(
        Document, Document.id == Chunk.document_id).where(Document.status == "ready")

    vec_rows = []
    try:
        qvec = (await get_embedder().embed([query]))[0]
        dist = Chunk.embedding.cosine_distance(qvec)
        vec_rows = (await db.execute(
            base.add_columns((1 - dist).label("score")).order_by(dist).limit(k * 3))).all()
    except Exception as e:
        logger.warning("[RAG] Vector search không khả dụng (%s), sử dụng tìm kiếm từ khóa full-text.", e)

    words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 1][:12]
    kw_rows = []
    if words:
        tsq = func.to_tsquery("simple", " | ".join(words))
        tsv = func.to_tsvector("simple", Chunk.content)
        kw_rows = (await db.execute(
            base.add_columns(func.ts_rank(tsv, tsq).label("score"))
            .where(tsv.op("@@")(tsq)).order_by(desc("score")).limit(k * 3))).all()

    vec_score = {}
    valid_vec_rows = []
    for r in vec_rows:
        try:
            s = float(r.score)
            if not math.isnan(s):
                vec_score[r.id] = s
                valid_vec_rows.append(r)
        except Exception:
            pass

    if vec_score and max(vec_score.values()) < settings.rag_min_score and not kw_rows:
        return []

    if not vec_score and not kw_rows:
        return []

    fused: dict = {}
    for rows in (valid_vec_rows, kw_rows):
        for rank, r in enumerate(rows):
            e = fused.setdefault(r.id, {"id": r.id, "document_id": r.document_id,
                                        "title": r.title, "content": r.content, "rrf": 0.0})
            e["rrf"] += 1.0 / (60 + rank)
    ranked = sorted(fused.values(), key=lambda e: e["rrf"], reverse=True)[:k]
    for e in ranked:
        e["score"] = vec_score.get(e["id"], 0.5)
    return ranked
