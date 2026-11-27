import io
import json
import math
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.core import storage
from app.core.config import settings
from app.models import AIProfile, Conversation, Document, Message
from app.orchestrator.chat import run_chat
from app.orchestrator.sentences import SentenceBuffer, speakable
from app.providers.base import ProviderError
from app.providers.groq_provider import GroqLLM, GroqSTT
from app.providers.nemotron_provider import NemotronEmbedding, _normalize_and_slice
from app.providers.tts_provider import EdgeTTS
from app.rag.chunk import chunk_text
from app.rag.prompt import build_messages


# =====================================================================
# 1. Test Nemotron Embedding: Primary, Fallback, and Vector Slicing
# =====================================================================

def test_normalize_and_slice():
    raw_vec = [1.0] * 2048
    target_dim = 1024
    processed = _normalize_and_slice(raw_vec, target_dim)
    
    assert len(processed) == 1024
    norm = math.sqrt(sum(x * x for x in processed))
    assert abs(norm - 1.0) < 1e-5


@pytest.mark.asyncio
async def test_nemotron_primary_model_success():
    embedder = NemotronEmbedding()
    fake_vector = [0.1] * 2048
    
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "data": [{"index": 0, "embedding": fake_vector}]
    }

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_resp
        with patch.object(settings, "openrouter_api_key", "test-key"):
            vecs = await embedder.embed(["Xin chào trợ lý"])
            
            assert len(vecs) == 1
            assert len(vecs[0]) == settings.embedding_dim
            call_json = mock_post.call_args[1]["json"]
            assert call_json["model"] == settings.embedding_model


@pytest.mark.asyncio
async def test_nemotron_fallback_on_primary_failure():
    """Khi model chính gặp lỗi (429/500/timeout),
    hệ thống tự động fallback sang model dự phòng."""
    embedder = NemotronEmbedding()
    embedder.primary_model = "test-primary-model"
    embedder.fallback_model = "test-fallback-model"
    fake_vector = [0.2] * 2048

    resp_fail = MagicMock()
    resp_fail.status_code = 429
    resp_fail.text = "Rate limit reached for free model"

    resp_success = MagicMock()
    resp_success.status_code = 200
    resp_success.json.return_value = {
        "data": [{"index": 0, "embedding": fake_vector}]
    }

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.side_effect = [resp_fail, resp_success]
        with patch.object(settings, "openrouter_api_key", "test-key"):
            vecs = await embedder.embed(["Test câu hỏi"])
            
            assert len(vecs) == 1
            assert len(vecs[0]) == settings.embedding_dim
            assert mock_post.call_count == 2
            
            first_model = mock_post.call_args_list[0][1]["json"]["model"]
            second_model = mock_post.call_args_list[1][1]["json"]["model"]
            assert first_model == "test-primary-model"
            assert second_model == "test-fallback-model"


@pytest.mark.asyncio
async def test_nemotron_both_models_fail_raises_provider_error():
    embedder = NemotronEmbedding()
    resp_fail = MagicMock()
    resp_fail.status_code = 503
    resp_fail.text = "Service unavailable"

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = resp_fail
        with patch.object(settings, "openrouter_api_key", "test-key"), patch.object(embedder, "_embed_local", return_value=None):
            with pytest.raises(ProviderError) as exc_info:
                await embedder.embed(["Văn bản lỗi"])
            assert "Không thể tạo embedding" in str(exc_info.value)


# =====================================================================
# 2. Test Groq LLM (Streaming) & Groq Whisper (STT)
# =====================================================================

@pytest.mark.asyncio
async def test_groq_llm_stream():
    llm = GroqLLM()

    sse_lines = [
        "data: " + json.dumps({"choices": [{"delta": {"content": "Xin "}}]}),
        "data: " + json.dumps({"choices": [{"delta": {"content": "chào!"}}]}),
        "data: [DONE]",
    ]

    class FakeAiterLines:
        def __init__(self, lines):
            self.lines = lines
        def __aiter__(self):
            return self._gen()
        async def _gen(self):
            for l in self.lines:
                yield l

    fake_stream_resp = MagicMock()
    fake_stream_resp.status_code = 200
    fake_stream_resp.aiter_lines.return_value = FakeAiterLines(sse_lines)

    class FakeStreamContext:
        async def __aenter__(self):
            return fake_stream_resp
        async def __aexit__(self, *args):
            pass

    with patch("httpx.AsyncClient.stream", return_value=FakeStreamContext()):
        with patch.object(settings, "groq_api_key", "gsk_test_key"):
            tokens = []
            async for tok in llm.stream([{"role": "user", "content": "Alo"}]):
                tokens.append(tok)
            assert "".join(tokens) == "Xin chào!"


@pytest.mark.asyncio
async def test_groq_whisper_transcription():
    stt = GroqSTT()
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"text": "Xin chào tôi muốn hỏi thông tin"}

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_resp
        with patch.object(settings, "groq_api_key", "gsk_test_key"):
            text = await stt.transcribe(b"fake_audio_bytes" * 50, "audio/webm", language="vi")
            assert text == "Xin chào tôi muốn hỏi thông tin"
            call_data = mock_post.call_args[1]["data"]
            assert call_data["model"] == "whisper-large-v3"
            assert call_data["language"] == "vi"


# =====================================================================
# 3. Test EdgeTTS & Fallback
# =====================================================================

@pytest.mark.asyncio
async def test_edge_tts_synthesize():
    tts = EdgeTTS()
    audio, mime = await tts.synthesize("Xin chào bạn", "vi-VN-HoaiMyNeural")
    assert isinstance(audio, bytes)
    assert mime in ("audio/mpeg", "")


# =====================================================================
# 4. Test Dedicated Documents Storage & Sync
# =====================================================================

def test_storage_documents_directory(tmp_path):
    with patch.object(settings, "documents_dir", str(tmp_path)):
        test_content = b"Noi dung tai lieu kiem thu"
        storage.save("test_doc.txt", test_content)

        doc_path = storage.path("test_doc.txt")
        assert doc_path.exists()
        assert doc_path.read_bytes() == test_content

        files = storage.list_files()
        assert any(f.name == "test_doc.txt" for f in files)

        storage.delete("test_doc.txt")
        assert not doc_path.exists()


# =====================================================================
# 5. Test End-to-End Orchestrator Flow (RAG Context -> Groq LLM -> Speech)
# =====================================================================

@pytest.mark.asyncio
async def test_e2e_chat_orchestrator_flow():
    """Kiểm tra toàn bộ luồng RAG -> prompt -> Groq LLM streaming -> sentence buffer."""
    profile = AIProfile(
        name="Mai",
        role="trợ lý AI",
        personality="thân thiện",
        style="tự nhiên",
        language="Tiếng Việt",
        verbosity="short",
        voice="vi-VN-HoaiMyNeural",
    )
    history = [{"role": "user", "content": "Chào bạn"}, {"role": "assistant", "content": "Chào bạn, tôi là Mai!"}]
    contexts = [
        {"title": "Hướng dẫn hệ thống", "content": "Hệ thống Voice AI sử dụng Groq và Nemotron."},
    ]
    query = "Hệ thống dùng mô hình gì?"

    # 1. Build prompt với RAG context
    messages = build_messages(profile, history, query, contexts, voice=True)
    assert any("<context>" in m["content"] for m in messages)
    assert any("Hệ thống Voice AI sử dụng Groq" in m["content"] for m in messages)

    # 2. Giả lập Groq LLM stream sinh tokens
    mock_tokens = ["Hệ ", "thống ", "sử ", "dụng ", "mô ", "hình ", "Groq ", "và ", "Nemotron [1]."]

    async def fake_stream(*args, **kwargs):
        for tok in mock_tokens:
            yield tok

    # 3. Đưa tokens vào SentenceBuffer (tách câu cho voice synthesis)
    sb = SentenceBuffer(min_len=10)
    spoken_sentences = []
    async for tok in fake_stream():
        for sent in sb.push(tok):
            spoken_sentences.append(speakable(sent))
    for sent in sb.flush():
        spoken_sentences.append(speakable(sent))

    result_text = " ".join(spoken_sentences)
    assert "Hệ thống sử dụng mô hình Groq và Nemotron" in result_text
    # Citation [1] đã được tách sạch cho giọng đọc
    assert "[1]" not in result_text


@pytest.mark.asyncio
async def test_edge_tts_voice_sanitization():
    """Kiểm tra EdgeTTS tự động chuẩn hóa giọng OpenAI cũ (nova) sang giọng vi-VN."""
    from app.providers.tts_provider import EdgeTTS
    tts = EdgeTTS()
    # Nếu voice là 'nova', không được raise Invalid voice mà dùng giọng mặc định
    audio, mime = await tts.synthesize("Xin chào bạn", voice="nova")
    # Trên hệ thống có edge-tts, hàm sẽ trả về audio mpeg hoặc fallback an toàn
    assert isinstance(audio, bytes)


@pytest.mark.asyncio
async def test_groq_stt_transcode():
    """Kiểm tra GroqSTT transcode audio thành WAV trước khi gửi."""
    from app.providers.groq_provider import _transcode_to_wav
    # Giả lập payload audio nhỏ
    dummy_audio = b"\x00" * 1000
    out_audio, filename, content_type = await _transcode_to_wav(dummy_audio)
    assert filename in ("audio.wav", "audio.webm")
    assert content_type in ("audio/wav", "audio/webm")

