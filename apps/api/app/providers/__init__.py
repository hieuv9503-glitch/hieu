from ..core.config import settings
from . import groq_provider as g
from . import nemotron_provider as n
from . import openai_provider as o
from . import tts_provider as t

_REG = {
    # Mặc định: LLM & STT (Whisper) qua GROQ, Embedding qua Nemotron (với fallback 3.5), TTS qua EdgeTTS / Trình duyệt
    "groq": dict(
        llm=g.GroqLLM,
        emb=n.NemotronEmbedding,
        stt=g.GroqSTT,
        tts=t.EdgeTTS,
    ),
    # OpenAI provider (tùy chọn khi cần)
    "openai": dict(
        llm=o.OpenAILLM,
        emb=n.NemotronEmbedding,
        stt=o.OpenAISTT,
        tts=t.OpenAITTS,
    ),
}


def _get(kind: str):
    prov = settings.provider.lower()
    if prov not in _REG:
        prov = "groq"
    return _REG[prov][kind]()


def get_llm(): return _get("llm")
def get_embedder(): return _get("emb")
def get_stt(): return _get("stt")
def get_tts(): return _get("tts")
