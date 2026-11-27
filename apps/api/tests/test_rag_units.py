from app.orchestrator.sentences import SentenceBuffer, speakable
from app.rag.chunk import chunk_text
from app.rag.extract import _assert_public, clean_text
import pytest


def test_chunk_respects_size_and_keeps_text():
    text = "\n\n".join(f"Đoạn số {i}. " + "nội dung " * 60 for i in range(10))
    chunks = chunk_text(text, size=800, overlap=100)
    assert chunks and all(len(c) <= 800 for c in chunks)
    assert "Đoạn số 9" in " ".join(chunks)


def test_long_paragraph_is_split():
    assert len(chunk_text("từ " * 2000, size=500, overlap=50)) > 5


def test_sentence_buffer_streams_sentences():
    sb = SentenceBuffer(min_len=10)
    out = []
    for tok in ["Xin chào bạn, ", "tôi là Mai. ", "Tôi có thể ", "giúp gì cho bạn?"]:
        out += sb.push(tok)
    out += sb.flush()
    assert out == ["Xin chào bạn, tôi là Mai.", "Tôi có thể giúp gì cho bạn?"]


def test_speakable_strips_markdown_and_citations():
    assert speakable("**Giá** là 5 triệu [1].") == "Giá là 5 triệu ."


def test_clean_text():
    assert clean_text("a\x00  b\n\n\n\nc") == "a b\n\nc"


def test_ssrf_blocked():
    with pytest.raises(ValueError):
        _assert_public("http://127.0.0.1/admin")
    with pytest.raises(ValueError):
        _assert_public("file:///etc/passwd")
