from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_BASE_DIR = Path(__file__).resolve().parent.parent.parent
_ENV_FILE = str(_BASE_DIR / ".env") if (_BASE_DIR / ".env").is_file() else ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")

    database_url: str = "postgresql+asyncpg://voice:voice@localhost:5432/voice"
    jwt_secret: str = "change-me-in-production"
    jwt_expire_minutes: int = 60 * 24
    allow_registration: bool = True
    cors_origins: str = "http://localhost:3000"

    # Provider: "groq" (mặc định) hoặc "openai"
    provider: str = "groq"

    # GROQ configuration (cho LLM và Whisper STT)
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_llm_model: str = "llama-3.3-70b-versatile"
    groq_whisper_model: str = "whisper-large-v3"

    # OpenRouter / NVIDIA Nemotron Embedding (với cơ chế tự động fallback)
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    embedding_model: str = "nvidia/nemotron-3.5-embed-1b:free"
    embedding_fallback_model: str = "nvidia/nemotron-3.5-embed-1b:free"
    # Nemotron 3.5 Embed hỗ trợ Matryoshka dimension (1024 chiều tối ưu cho pgvector HNSW index)
    embedding_dim: int = 1024

    # Text-to-Speech
    tts_voice: str = "vi-VN-HoaiMyNeural"

    # OpenAI configuration (tùy chọn)
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_tts_model: str = "tts-1"

    # Thư mục lưu trữ tài liệu
    documents_dir: str = "./documents"
    storage_dir: str = "./documents"
    max_upload_mb: int = 25
    rag_top_k: int = 5
    rag_min_score: float = 0.25
    history_turns: int = 8
    rate_limit_per_min: int = 60

    @property
    def llm_model(self) -> str:
        return self.groq_llm_model if self.provider == "groq" else "gpt-4o-mini"

    @property
    def stt_model(self) -> str:
        return self.groq_whisper_model if self.provider == "groq" else "whisper-1"


settings = Settings()
