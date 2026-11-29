"""Application settings, read from environment variables and an optional .env file."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Typed configuration. Paths default to the repo layout; Docker Compose overrides them."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "RAG Playground"
    app_version: str = "0.1.0"
    environment: str = "dev"
    log_level: str = "INFO"
    log_json: bool = False

    data_dir: Path = REPO_DIR / "data"
    content_dir: Path = REPO_DIR / "content"
    samples_dir: Path = REPO_DIR / "samples"
    recipes_dir: Path = REPO_DIR / "recipes"
    database_url: str | None = None
    provider_catalog_path: Path = APP_DIR / "llm" / "registry.yaml"
    # Downloaded local models (FastEmbed, sentence-transformers…); a Docker volume in compose.
    model_cache_dir: Path = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))

    cors_origins: list[str] = ["http://localhost:4200", "http://127.0.0.1:4200"]

    chroma_host: str = "localhost"
    chroma_port: int = 8001
    ollama_base_url: str = "http://localhost:11434"

    # When true, every component or provider that sends data to a cloud service is unavailable.
    privacy_mode: bool = False

    max_concurrent_runs: int = 4
    provider_timeout_s: float = 90.0
    discovery_timeout_s: float = 6.0
    discovery_ttl_s: float = 300.0
    status_timeout_s: float = 2.5
    # CPU-only Ollama is slow to read long prompts, so local generation gets a longer timeout.
    local_llm_timeout_s: float = 600.0

    max_upload_mb: int = 25
    max_upload_pages: int = 300

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{(self.data_dir / 'app.db').resolve()}"

    @property
    def sync_database_url(self) -> str:
        return self.resolved_database_url.replace("+aiosqlite", "")

    @property
    def artifacts_dir(self) -> Path:
        return self.data_dir / "artifacts"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def cache_db_path(self) -> Path:
        return self.data_dir / "cache.sqlite"

    @property
    def chroma_url(self) -> str:
        return f"http://{self.chroma_host}:{self.chroma_port}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
