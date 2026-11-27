from ..core.config import settings
from . import gemini_provider as g
from . import mock_provider as m
from . import openai_provider as o

_REG = {
    "openai": dict(llm=o.OpenAILLM, emb=o.OpenAIEmbedding, stt=o.OpenAISTT, tts=o.OpenAITTS),
    # Gemini lo phần chữ + embedding; nghe/nói do trình duyệt đảm nhiệm (MockSTT/TTS trả rỗng => client tự đọc)
    "gemini": dict(llm=g.GeminiLLM, emb=g.GeminiEmbedding, stt=m.MockSTT, tts=m.MockTTS),
    "mock": dict(llm=m.MockLLM, emb=m.MockEmbedding, stt=m.MockSTT, tts=m.MockTTS),
}


def _get(kind):
    return _REG.get(settings.provider, _REG["mock"])[kind]()


def get_llm(): return _get("llm")
def get_embedder(): return _get("emb")
def get_stt(): return _get("stt")
def get_tts(): return _get("tts")
