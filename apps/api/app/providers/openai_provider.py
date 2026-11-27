import json
from typing import AsyncIterator

import httpx

from ..core.config import settings
from .base import EmbeddingProvider, LLMProvider, ProviderError, STTProvider, TTSProvider


def _h():
    return {"Authorization": f"Bearer {settings.openai_api_key}"}


def _check(r: httpx.Response):
    if r.status_code >= 400:
        raise ProviderError(f"Lỗi nhà cung cấp AI ({r.status_code}): {r.text[:300]}")


class OpenAILLM(LLMProvider):
    async def stream(self, messages, temperature=0.4, max_tokens=None) -> AsyncIterator[str]:
        body = {"model": settings.llm_model, "messages": messages,
                "temperature": temperature, "stream": True}
        if max_tokens:
            body["max_tokens"] = max_tokens
        async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=120)) as c:
            async with c.stream("POST", f"{settings.openai_base_url}/chat/completions",
                                headers=_h(), json=body) as r:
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


class OpenAIEmbedding(EmbeddingProvider):
    async def embed(self, texts):
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{settings.openai_base_url}/embeddings", headers=_h(),
                             json={"model": settings.embedding_model, "input": texts})
            _check(r)
            data = sorted(r.json()["data"], key=lambda d: d["index"])
            return [d["embedding"] for d in data]


class OpenAISTT(STTProvider):
    async def transcribe(self, audio, mime, language=None):
        ext = "mp4" if "mp4" in mime else "ogg" if "ogg" in mime else "webm"
        data = {"model": settings.stt_model}
        if language:
            data["language"] = language
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{settings.openai_base_url}/audio/transcriptions", headers=_h(),
                             files={"file": (f"audio.{ext}", audio, mime)}, data=data)
            _check(r)
            return r.json().get("text", "").strip()


class OpenAITTS(TTSProvider):
    async def synthesize(self, text, voice, speed=1.0):
        body = {"model": settings.tts_model, "voice": voice or settings.tts_voice,
                "input": text, "response_format": "mp3"}
        if abs(speed - 1.0) > 0.01:
            body["speed"] = speed
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{settings.openai_base_url}/audio/speech", headers=_h(), json=body)
            _check(r)
            return r.content, "audio/mpeg"
