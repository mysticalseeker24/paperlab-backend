"""
PaperLabs Playground Backend — Application Settings.

Single source of truth for all configuration.
Reads from environment variables with .env fallback.
"""

from __future__ import annotations

import json
from pathlib import Path
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── App ──
    app_name: str = "paperlabs-playground"
    app_env: Literal["development", "staging", "production"] = "development"
    debug: bool = True
    api_prefix: str = "/api/playground"
    cors_origins: str = '["http://localhost:3000"]'

    # ── Database ──
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/paperlabs"
    database_echo: bool = False

    # ── Redis ──
    redis_url: str = "redis://localhost:6379/0"

    # ── LLM ──
    gemini_api_key: str = ""
    gemini_model_default: str = "gemini-2.5-flash"
    gemini_model_premium: str = "gemini-2.5-pro-preview-06-05"
    gemini_embedding_model: str = "gemini-embedding-001"

    # ── Literature APIs ──
    openalex_api_key: str = ""
    openalex_email: str = ""
    semantic_scholar_api_key: str = ""
    crossref_email: str = ""

    # ── Storage ──
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_path: str = "./storage/uploads"

    # ── Rate Limits (requests per minute) ──
    openalex_rpm: int = 100
    semantic_scholar_rpm: int = 60
    arxiv_rpm: int = 20
    crossref_rpm: int = 50

    @property
    def parsed_cors_origins(self) -> list[str]:
        try:
            return json.loads(self.cors_origins)
        except (json.JSONDecodeError, TypeError):
            return ["http://localhost:3000"]

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_local_path)
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
