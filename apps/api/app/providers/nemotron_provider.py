import asyncio
import logging
import math
import time
from typing import Any

import httpx

from ..core.config import settings
from .base import EmbeddingProvider, ProviderError

logger = logging.getLogger(__name__)


def _normalize_and_slice(vec: list[float], target_dim: int) -> list[float]:
    """Cắt vector theo target_dim (MRL) và chuẩn hóa lại L2."""
    if len(vec) > target_dim:
        vec = vec[:target_dim]
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        return [x / norm for x in vec]
    return vec


_local_fastembed = None
_openrouter_disabled_until = 0.0


def _get_local_fastembed():
    global _local_fastembed
    if _local_fastembed is None:
        try:
            from fastembed import TextEmbedding
            _local_fastembed = TextEmbedding(model_name="intfloat/multilingual-e5-large")
            logger.info("Đã khởi tạo model embedding local intfloat/multilingual-e5-large")
        except Exception as e:
            logger.warning("Không thể tải fastembed local: %s", e)
    return _local_fastembed


class NemotronEmbedding(EmbeddingProvider):
    """Embedding model: Hỗ trợ OpenRouter (nvidia/nemotron) với fallback cục bộ siêu tốc ONNX (multilingual-e5-large)."""

    def __init__(self):
        self.primary_model = settings.embedding_model or "nvidia/nemotron-3.5-embed-1b:free"
        self.fallback_model = settings.embedding_fallback_model or "nvidia/nemotron-3.5-embed-1b:free"
        self.base_url = settings.openrouter_base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        if not settings.openrouter_api_key:
            raise ProviderError("OPENROUTER_API_KEY chưa được cấu hình. Hãy điền OPENROUTER_API_KEY trong .env")
        return {
            "Authorization": f"Bearer {settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/voice-ai",
            "X-Title": "Voice AI Assistant",
        }

    def _embed_local(self, texts: list[str]) -> list[list[float]] | None:
        m = _get_local_fastembed()
        if not m:
            return None
        target_dim = settings.embedding_dim
        vectors = []
        for vec in m.embed(texts):
            vectors.append(_normalize_and_slice(list(vec), target_dim))
        return vectors

    async def _embed_with_model(self, client: httpx.AsyncClient, model: str, texts: list[str]) -> list[list[float]]:
        url = f"{self.base_url}/embeddings"
        body: dict[str, Any] = {
            "model": model,
            "input": texts,
            "encoding_format": "float",
        }
        r = await client.post(url, headers=self._headers(), json=body)
        if r.status_code >= 400:
            hint = ""
            if r.status_code in (401, 403):
                hint = " Kiểm tra lại OPENROUTER_API_KEY."
            elif r.status_code == 429:
                hint = " Đã chạm giới hạn rate limit của model miễn phí."
            raise ProviderError(f"OpenRouter embedding ({r.status_code}) cho model '{model}'.{hint} {r.text[:250]}")

        payload = r.json()
        data = payload.get("data")
        if not data:
            raise ProviderError(f"Phản hồi embedding rỗng từ model '{model}': {payload}")

        sorted_data = sorted(data, key=lambda d: d.get("index", 0))
        target_dim = settings.embedding_dim
        return [_normalize_and_slice(d["embedding"], target_dim) for d in sorted_data]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        global _openrouter_disabled_until
        if not texts:
            return []

        now = time.time()
        # Nếu OpenRouter đang tạm khóa do 429 Rate limit, chuyển thẳng sang Local ONNX
        if now < _openrouter_disabled_until:
            local_vecs = await asyncio.to_thread(self._embed_local, texts)
            if local_vecs:
                return local_vecs

        async with httpx.AsyncClient(timeout=60) as client:
            try:
                return await self._embed_with_model(client, self.primary_model, texts)
            except Exception as e:
                if "429" in str(e):
                    _openrouter_disabled_until = time.time() + 600
                logger.warning(
                    "Model embedding chính '%s' thất bại: %s. Thử fallback...",
                    self.primary_model, e
                )
                try:
                    return await self._embed_with_model(client, self.fallback_model, texts)
                except Exception as e2:
                    if "429" in str(e2):
                        _openrouter_disabled_until = time.time() + 600
                    logger.warning("OpenRouter embedding không khả dụng (%s), chuyển sang model local ONNX...", e2)
                    local_vecs = await asyncio.to_thread(self._embed_local, texts)
                    if local_vecs:
                        return local_vecs
                    raise ProviderError(
                        f"Không thể tạo embedding (cả OpenRouter và Local đều lỗi): {e2}"
                    ) from e2
