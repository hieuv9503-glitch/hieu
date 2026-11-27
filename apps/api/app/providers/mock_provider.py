"""Provider giả lập: chạy được khi chưa có API key để thử toàn bộ luồng."""
import asyncio
import hashlib
import math
import re

from ..core.config import settings
from .base import EmbeddingProvider, LLMProvider, STTProvider, TTSProvider


def _vec(text: str) -> list[float]:
    v = [0.0] * settings.embedding_dim
    for w in re.findall(r"\w+", text.lower()):
        h = int(hashlib.md5(w.encode()).hexdigest(), 16)
        v[h % settings.embedding_dim] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class MockEmbedding(EmbeddingProvider):
    async def embed(self, texts):
        return [_vec(t) for t in texts]


class MockLLM(LLMProvider):
    async def stream(self, messages, temperature=0.4, max_tokens=None):
        last = messages[-1]["content"]
        m = re.search(r"<context>(.*?)</context>", last, re.S)
        if m and m.group(1).strip():
            first = m.group(1).strip().split("\n")[0][:200]
            reply = f"(Chế độ mock) Theo tài liệu: {first} [1]. Hãy cấu hình API key để có câu trả lời thật."
        else:
            reply = "(Chế độ mock) Hiện chưa có dữ liệu liên quan trong kho kiến thức. Hãy cấu hình API key để dùng AI thật."
        for w in reply.split(" "):
            await asyncio.sleep(0.02)
            yield w + " "


class MockSTT(STTProvider):
    async def transcribe(self, audio, mime, language=None):
        return "(mock) Chưa cấu hình dịch vụ nhận diện giọng nói"


class MockTTS(TTSProvider):
    async def synthesize(self, text, voice, speed=1.0):
        return b"", ""  # client sẽ dùng speechSynthesis của trình duyệt
