import asyncio
import io
import logging

import httpx

from ..core.config import settings
from .base import ProviderError, TTSProvider

logger = logging.getLogger(__name__)


_OPENAI_VOICES = {"nova", "alloy", "echo", "fable", "onyx", "shimmer"}


class EdgeTTS(TTSProvider):
    """Text-to-Speech dùng edge-tts miễn phí với giọng đọc tiếng Việt/Anh chất lượng cao.
    Nếu không cài edge-tts hoặc gặp lỗi, trả về (b'', '') để client tự đọc bằng Web Speech API."""

    def __init__(self):
        self._has_edge = False
        try:
            import edge_tts  # noqa: F401
            self._has_edge = True
        except ImportError:
            self._has_edge = False

    async def synthesize(self, text: str, voice: str, speed: float = 1.0) -> tuple[bytes, str]:
        if not text.strip():
            return b"", ""

        if not self._has_edge:
            # Client browser fallback
            return b"", ""

        import edge_tts

        target_voice = voice
        if not target_voice or target_voice in _OPENAI_VOICES or "-" not in target_voice:
            target_voice = settings.tts_voice or "vi-VN-HoaiMyNeural"

        speed_pct = int((speed - 1.0) * 100)
        rate_str = f"{'+' if speed_pct >= 0 else ''}{speed_pct}%"

        # Danh sách các giọng thử nghiệm lần lượt nếu gặp lỗi
        candidate_voices = [target_voice]
        alt_voice = "vi-VN-NamMinhNeural" if "HoaiMy" in target_voice else "vi-VN-HoaiMyNeural"
        if alt_voice not in candidate_voices:
            candidate_voices.append(alt_voice)

        for v in candidate_voices:
            for attempt in range(2):
                try:
                    communicate = edge_tts.Communicate(text, v, rate=rate_str)
                    buf = io.BytesIO()
                    async for chunk in communicate.stream():
                        if chunk["type"] == "audio":
                            buf.write(chunk["data"])

                    audio_data = buf.getvalue()
                    if audio_data:
                        return audio_data, "audio/mpeg"
                except Exception as e:
                    logger.warning("Edge-TTS lỗi ở giọng '%s' (lần thử %d): %s", v, attempt + 1, e)
                    await asyncio.sleep(0.3)

        logger.warning("Edge-TTS không thể tổng hợp giọng sau tất cả các lần thử. Trả về fallback.")
        return b"", ""


class OpenAITTS(TTSProvider):
    """TTS qua OpenAI API (tts-1, tts-1-hd, gpt-4o-mini-tts...)."""

    async def synthesize(self, text: str, voice: str, speed: float = 1.0) -> tuple[bytes, str]:
        if not settings.openai_api_key:
            return b"", ""
        body = {
            "model": settings.openai_tts_model,
            "voice": voice or settings.tts_voice,
            "input": text,
            "response_format": "mp3",
        }
        if abs(speed - 1.0) > 0.01:
            body["speed"] = speed
        url = f"{settings.openai_base_url.rstrip('/')}/audio/speech"
        headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(url, headers=headers, json=body)
            if r.status_code >= 400:
                raise ProviderError(f"OpenAI TTS ({r.status_code}): {r.text[:200]}")
            return r.content, "audio/mpeg"
