"""Single place for settings. Defaults match docker-compose.yml (local Docker)."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    postgres_url: str = "postgresql+psycopg2://voice_agent:voice_agent@localhost:5432/voice_agent"
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "voice_agent"
    llm_mode: str = "mock"  # "mock" (default, tests/dev) or "real" (Gemini, demo traces)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    langsmith_enabled: bool = False
    langsmith_project: str = "voice-agent"


ENV_FILE = Path(__file__).resolve().parent.parent / ".env"  # project-root .env


def get_settings() -> Settings:
    load_dotenv(ENV_FILE)  # keys/mode live there; silently ignored if absent
    return Settings(
        postgres_url=os.getenv("POSTGRES_URL", Settings.postgres_url),
        mongo_uri=os.getenv("MONGO_URI", Settings.mongo_uri),
        mongo_db_name=os.getenv("MONGO_DB_NAME", Settings.mongo_db_name),
        llm_mode=os.getenv("LLM_MODE", Settings.llm_mode),
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", Settings.gemini_model),
        langsmith_enabled=os.getenv("LANGSMITH_TRACING_V2", "").lower() == "true",
        langsmith_project=os.getenv("LANGSMITH_PROJECT", Settings.langsmith_project),
    )
