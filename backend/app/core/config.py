import logging
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings

# .env lives next to this file's grandparent (backend/.env), resolved at import
# time so the app starts correctly regardless of the working directory.
_ENV_FILE = str(Path(__file__).resolve().parent.parent.parent / ".env")

logger = logging.getLogger("parseqri.config")


class Settings(BaseSettings):
    # ── Core ──────────────────────────────────────────────────────────────
    DATABASE_URL: str
    APP_ENV: str = "development"

    # ── Ollama ────────────────────────────────────────────────────────────
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "phi3:mini"

    # ── ChromaDB ──────────────────────────────────────────────────────────
    CHROMA_PERSIST_DIRECTORY: str = "data/chroma_db"
    CHROMA_COLLECTION_NAME: str = "schema_metadata"
    CHROMA_DB_SCHEMA_COLLECTION: str = "db_schemas"

    # ── JWT ───────────────────────────────────────────────────────────────
    SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440

    # ── DB credential encryption (Fernet) ─────────────────────────────────
    DB_ENCRYPTION_KEY: str

    # ── Query cache (Phase 4) ─────────────────────────────────────────────
    QUERY_CACHE_TTL_SECONDS: int = 3600
    QUERY_CACHE_FUZZY_THRESHOLD: float = 85.0

    # ── Schema Cache (Phase 4.2) ──────────────────────────────────────────
    SCHEMA_CACHE_DIR: str = "data/schema_cache"

    # ── Schema Extraction Exclusions ──────────────────────────────────────
    EXCLUDED_SCHEMAS: list[str] = ["sys", "information_schema", "guest", "db_accessadmin", "db_backupoperator", "db_datareader", "db_datawriter", "db_ddladmin", "db_denydatareader", "db_denydatawriter", "db_owner", "db_securityadmin"]
    EXCLUDED_TABLES: list[str] = ["sysdiagrams"]

    class Config:
        env_file = _ENV_FILE
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    s = Settings()
    logger.info(
        "[Config] Loaded — env=%s db_host=%s app_env=%s",
        _ENV_FILE,
        s.DATABASE_URL.split("@")[-1] if "@" in s.DATABASE_URL else "?",
        s.APP_ENV,
    )
    return s


settings = get_settings()
