from abc import ABC, abstractmethod
from typing import AsyncIterator


class ProviderError(Exception):
    pass


class LLMProvider(ABC):
    @abstractmethod
    def stream(self, messages: list[dict], temperature: float = 0.4,
               max_tokens: int | None = None) -> AsyncIterator[str]: ...


class EmbeddingProvider(ABC):
    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class STTProvider(ABC):
    @abstractmethod
    async def transcribe(self, audio: bytes, mime: str, language: str | None = None) -> str: ...


class TTSProvider(ABC):
    @abstractmethod
    async def synthesize(self, text: str, voice: str, speed: float = 1.0) -> tuple[bytes, str]:
        """Trả về (audio_bytes, mime). audio rỗng => client dùng giọng đọc của trình duyệt."""
