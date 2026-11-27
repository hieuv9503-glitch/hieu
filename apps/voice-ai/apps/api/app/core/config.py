from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://voice:voice@localhost:5432/voice"
    jwt_secret: str = "change-me-in-production"
    jwt_expire_minutes: int = 60 * 24
    allow_registration: bool = True
    cors_origins: str = "http://localhost:3000"

    # Provider: "mock" (không cần API key) hoặc "openai" (mọi API tương thích OpenAI)
    provider: str = "mock"
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536
    stt_model: str = "whisper-1"
    tts_model: str = "gpt-4o-mini-tts"
    tts_voice: str = "nova"

    # Google AI Studio (Gemini)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-flash-latest"   # đổi thành tên model chính xác trong AI Studio nếu lỗi
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_reasoning_effort: str = "low"        # low/minimal giúp trả lời nhanh hơn cho voice

    storage_dir: str = "./storage"
    max_upload_mb: int = 25
    rag_top_k: int = 5
    rag_min_score: float = 0.25
    history_turns: int = 8
    rate_limit_per_min: int = 60


settings = Settings()
