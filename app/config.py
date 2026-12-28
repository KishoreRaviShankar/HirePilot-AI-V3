from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "HirePilot AI"
    secret_key: str = "change-this-local-secret"
    database_url: str = "sqlite:///./hirepilot.db"
    gemini_api_key: str = ""
    groq_api_key: str = ""
    llm_extract_provider: str = "gemini"
    llm_reason_provider: str = "groq"
    llm_write_provider: str = "groq"
    llm_resume_provider: str = "gemini"
    llm_cover_letter_provider: str = "groq"
    llm_interview_provider: str = "gemini"
    llm_career_provider: str = "groq"
    gemini_model_fast: str = "gemini-3.6-flash"
    gemini_model_reasoning: str = "gemini-3.6-flash"
    gemini_model_writing: str = "gemini-3.6-flash"
    gemini_model_resume: str = "gemini-3.6-flash"
    gemini_model_cover_letter: str = "gemini-3.6-flash"
    gemini_model_interview: str = "gemini-3.6-flash"
    gemini_model_career: str = "gemini-3.6-flash"
    groq_model_fast: str = "openai/gpt-oss-20b"
    groq_model_reasoning: str = "openai/gpt-oss-120b"
    groq_model_writing: str = "openai/gpt-oss-120b"
    groq_model_resume: str = "openai/gpt-oss-120b"
    groq_model_cover_letter: str = "openai/gpt-oss-120b"
    groq_model_interview: str = "openai/gpt-oss-120b"
    groq_model_career: str = "openai/gpt-oss-120b"
    llm_fallback_provider: str = "gemini"
    gemini_fallback_model: str = "gemini-3.6-flash"
    groq_fallback_model: str = "openai/gpt-oss-120b"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    max_upload_mb: int = 12
    request_timeout_seconds: int = 40
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

settings = Settings()
