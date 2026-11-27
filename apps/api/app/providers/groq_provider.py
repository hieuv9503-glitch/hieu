import asyncio
import json
import logging
from typing import AsyncIterator

import httpx

from ..core.config import settings
from .base import LLMProvider, ProviderError, STTProvider

logger = logging.getLogger(__name__)


def _h():
    if not settings.groq_api_key:
        raise ProviderError("GROQ_API_KEY chưa được cấu hình. Hãy điền GROQ_API_KEY trong file apps/api/.env")
    return {
        "Authorization": f"Bearer {settings.groq_api_key}",
    }


def _check(r: httpx.Response, action: str = "Groq"):
    if r.status_code >= 400:
        hint = ""
        if r.status_code in (401, 403):
            hint = " Kiểm tra lại GROQ_API_KEY."
        elif r.status_code == 429:
            hint = " Đã vượt giới hạn tốc độ (rate limit) của Groq."
        elif r.status_code == 404:
            hint = " Tên model có thể không đúng hoặc đã ngừng hỗ trợ."
        raise ProviderError(f"Lỗi {action} ({r.status_code}).{hint} {r.text[:300]}")


async def _transcode_to_wav(audio: bytes) -> tuple[bytes, str, str]:
    """Chuyển đổi âm thanh sang WAV 16kHz mono chuẩn.
    Nếu audio đã là WAV chuẩn (RIFF header), gửi trực tiếp không cần qua ffmpeg."""
    header_preview = audio[:12].hex() if len(audio) >= 12 else ""
    logger.info("[Groq STT] Nhận audio %d bytes (header hex: %s)", len(audio), header_preview)

    # Nếu đã là WAV chuẩn (bắt đầu bằng 'RIFF' và chứa 'WAVE')
    if audio.startswith(b"RIFF") and len(audio) > 44 and b"WAVE" in audio[:12]:
        logger.info("[Groq STT] Audio là WAV chuẩn (%d bytes) -> Gửi trực tiếp tới Groq Whisper", len(audio))
        return audio, "audio.wav", "audio/wav"

    try:
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-hide_banner", "-loglevel", "error",
            "-y", "-i", "pipe:0",
            "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le",
            "-f", "wav", "pipe:1",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate(input=audio)
        if proc.returncode == 0 and len(stdout) > 44:
            logger.info("[Groq STT] ffmpeg transcode thành công -> %d bytes WAV", len(stdout))
            return stdout, "audio.wav", "audio/wav"
        logger.warning(
            "ffmpeg transcode thất bại (code %d): %s. Sẽ gửi audio dạng fallback.",
            proc.returncode, stderr.decode(errors="ignore")[:200]
        )
    except Exception as e:
        logger.warning("Không thể gọi ffmpeg (%s), gửi audio định dạng gốc.", e)

    return audio, "audio.webm", "audio/webm"


class GroqLLM(LLMProvider):
    """LLM chạy qua GROQ API (Llama 3.3, Llama 3.1, Mixtral...)."""

    async def stream(self, messages: list[dict], temperature: float = 0.4,
                     max_tokens: int | None = None) -> AsyncIterator[str]:
        body = {
            "model": settings.groq_llm_model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
            "reasoning_format": "hidden",
        }
        if max_tokens:
            body["max_tokens"] = max_tokens

        url = f"{settings.groq_base_url.rstrip('/')}/chat/completions"
        headers = _h()
        headers["Content-Type"] = "application/json"

        async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=120)) as client:
            async with client.stream("POST", url, headers=headers, json=body) as r:
                if r.status_code >= 400:
                    await r.aread()
                    _check(r, "Groq LLM")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    if not data:
                        continue
                    try:
                        chunk = json.loads(data)
                        choices = chunk.get("choices") or []
                        if choices:
                            delta = choices[0].get("delta", {}).get("content")
                            if delta:
                                yield delta
                    except json.JSONDecodeError:
                        continue


class GroqSTT(STTProvider):
    """Speech-to-Text dùng Whisper qua GROQ API (whisper-large-v3, whisper-large-v3-turbo)."""

    async def transcribe(self, audio: bytes, mime: str, language: str | None = None) -> str:
        if not audio or len(audio) < 500:
            logger.info("[Groq STT] Audio quá nhỏ hoặc rỗng (%d bytes), bỏ qua STT.", len(audio) if audio else 0)
            return ""

        t0 = asyncio.get_event_loop().time()
        # Transcode sang 16kHz mono WAV chuẩn để Groq Whisper xử lý mượt mà và không lỗi container
        wav_audio, filename, content_type = await _transcode_to_wav(audio)

        data = {
            "model": settings.groq_whisper_model,
            "response_format": "json",
            "temperature": "0.0",
        }
        if language:
            data["language"] = language

        url = f"{settings.groq_base_url.rstrip('/')}/audio/transcriptions"
        files = {
            "file": (filename, wav_audio, content_type)
        }

        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(url, headers=_h(), data=data, files=files)
            _check(r, "Groq Whisper STT")
            result = r.json()
            text = result.get("text", "").strip()
            elapsed = asyncio.get_event_loop().time() - t0
            logger.info("[Groq STT] Xong trong %.2fs (%d bytes gốc -> %d bytes %s) -> '%s'",
                        elapsed, len(audio), len(wav_audio), filename, text)

            # Lọc bỏ các câu hallucinate phổ biến khi file âm thanh là khoảng lặng / tiếng ồn nhẹ
            lowered = text.lower().strip(" .!?,")
            hallucinations = {"thank you", "subtitles by", "cảm ơn các bạn", "cảm ơn bạn", "hẹn gặp lại"}
            if lowered in hallucinations and len(audio) < 15000:
                logger.info("[Groq STT] Bỏ qua hallucination của Whisper: '%s'", text)
                return ""
            return text

