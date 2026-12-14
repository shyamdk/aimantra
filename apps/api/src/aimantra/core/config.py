"""Settings, loaded and validated once at startup (docs/04 §7). A missing or invalid value stops startup."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AI Mantra"
    env: Literal["dev", "test", "studio"] = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True

    database_url: PostgresDsn = Field(
        default=PostgresDsn("postgresql://aimantra:aimantra@127.0.0.1:5433/aimantra_dev"),
        description="SQLAlchemy / psycopg URL (postgresql://…)",
    )
    media_root: Path = Path("../../var/media")
    renderer_url: str = "http://127.0.0.1:3200"

    # money (docs/README conventions): planning rate, rupees per US dollar
    usd_inr_rate: float = Field(default=90.0, gt=0)

    @field_validator("media_root")
    @classmethod
    def _absolute_media(cls, v: Path) -> Path:
        return v.expanduser().resolve()

    @property
    def sqlalchemy_url(self) -> str:
        url = str(self.database_url)
        return url.replace("postgresql://", "postgresql+psycopg://", 1)

    @property
    def libpq_url(self) -> str:
        return str(self.database_url)


@lru_cache
def get_settings() -> Settings:
    return Settings()
