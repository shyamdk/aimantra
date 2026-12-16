"""Settings, loaded and validated once at startup (docs/04 §7). A missing or invalid value stops startup."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr, field_validator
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

    # sign-in (F1, docs/03 §14)
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    # comma-separated site addresses people open studio at; Google's redirect URI is built from these only
    public_origins: str = "http://localhost:3000"
    session_days: int = Field(default=14, ge=1, le=90)
    invite_days: int = Field(default=7, ge=1, le=90)
    signin_rate_per_minute: int = Field(default=20, ge=1)

    # trend sources (F3): YouTube Data API key for the "most popular" chart; empty leaves it off
    youtube_api_key: SecretStr = SecretStr("")

    # AI (F4): Claude reads ANTHROPIC_API_KEY itself (or an `ant auth login` profile in dev); the local
    # model server is Ollama on the host (studio's containers reach it at host.docker.internal)
    ollama_url: str = "http://127.0.0.1:11434"

    # voice (F8): ElevenLabs is optional (empty leaves it off); the free local voice's model files live
    # under <models dir>/kokoro (`make voice-models`). Empty models dir means <MEDIA_ROOT>/models.
    elevenlabs_api_key: SecretStr = SecretStr("")
    voice_models_dir_override: Path | None = Field(default=None, alias="VOICE_MODELS_DIR")

    # pictures (F7, D34): the local picture service on the host (scripts/image_server.py, `make
    # image-server`); studio's containers reach it at host.docker.internal
    image_server_url: str = "http://127.0.0.1:8189"

    @field_validator("public_origins")
    @classmethod
    def _origins(cls, v: str) -> str:
        items = [o.strip().rstrip("/") for o in v.split(",") if o.strip()]
        if not items:
            raise ValueError("PUBLIC_ORIGINS needs at least one address")
        for o in items:
            if not (o.startswith("http://") or o.startswith("https://")) or o.count("/") != 2:
                raise ValueError(f"PUBLIC_ORIGINS entry must be scheme://host[:port], got {o!r}")
        return ",".join(items)

    @property
    def origins(self) -> list[str]:
        return self.public_origins.split(",")

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret.get_secret_value())

    @field_validator("voice_models_dir_override", mode="before")
    @classmethod
    def _empty_is_unset(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("media_root")
    @classmethod
    def _absolute_media(cls, v: Path) -> Path:
        return v.expanduser().resolve()

    @property
    def voice_models_dir(self) -> Path:
        d = self.voice_models_dir_override
        return d.expanduser().resolve() if d else self.media_root / "models"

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
