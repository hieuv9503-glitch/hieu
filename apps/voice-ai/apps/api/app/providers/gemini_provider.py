"""Google AI Studio (Gemini API). Chat qua endpoint tương thích OpenAI, embedding qua endpoint gốc."""
import json
from typing import AsyncIterator

import httpx

from ..core.config import settings
from .base import EmbeddingProvider, LLMProvider, ProviderError

BASE = "https://generativelanguage.googleapis.com/v1beta"


def _check(r: httpx.Response):
    if r.status_code >= 400:
        hint = ""
        if r.status_code in (400, 403):
            hint = " Kiểm tra GEMINI_API_KEY và tên model."
        elif r.status_code == 404:
            hint = " Tên model có thể sai, hãy lấy tên chính xác trong Google AI Studio."
        elif r.status_code == 429:
            hint = " Đã vượt giới hạn tốc độ/hạn mức miễn phí, hãy thử lại sau."
        raise ProviderError(f"Lỗi Gemini ({r.status_code}).{hint} {r.text[:200]}")


class GeminiLLM(LLMProvider):
    async def stream(self, messages, temperature=0.4, max_tokens=None) -> AsyncIterator[str]:
        # Không gửi temperature/max_tokens: model Gemini mới khuyến nghị mặc định,
        # và max_tokens có thể bị "thinking" chiếm hết khiến câu trả lời rỗng.
        body = {"model": settings.gemini_model, "messages": messages, "stream": True}
        if settings.gemini_reasoning_effort:
            body["reasoning_effort"] = settings.gemini_reasoning_effort
        headers = {"Authorization": f"Bearer {settings.gemini_api_key}"}
        async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=120)) as c:
            async with c.stream("POST", f"{BASE}/openai/chat/completions", headers=headers, json=body) as r:
                if r.status_code >= 400:
                    await r.aread()
                    _check(r)
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    choices = json.loads(data).get("choices") or []
                    if choices:
                        delta = choices[0].get("delta", {}).get("content")
                        if delta:
                            yield delta


class GeminiEmbedding(EmbeddingProvider):
    async def embed(self, texts):
        model = f"models/{settings.gemini_embedding_model}"
        body = {"requests": [{"model": model, "content": {"parts": [{"text": t}]},
                              "outputDimensionality": settings.embedding_dim} for t in texts]}
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{BASE}/{model}:batchEmbedContents",
                             headers={"x-goog-api-key": settings.gemini_api_key}, json=body)
            _check(r)
            return [e["values"] for e in r.json()["embeddings"]]
