"""One entry point for every voice call: `speak(db, text=..., voice_id=...)`.

It picks the provider from the voice id ("kokoro:af_heart", "elevenlabs:<id>"), checks the monthly cap
before a paid call, and writes a `cost_entries` row for every call (₹0 for the local voice, so the
ledger shows every clip and who made it)."""

from __future__ import annotations

import uuid
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy.orm import Session

from aimantra.core import costs
from aimantra.core.config import get_settings
from aimantra.providers.tts.base import (
    SAMPLE_RATE,
    Speech,
    TTSError,
    TTSProvider,
    TTSSetupError,
    VoiceInfo,
    WordTime,
    parse_voice_id,
)

CONFIG = Path(__file__).resolve().parents[4] / "config" / "voice.yaml"

__all__ = [
    "SAMPLE_RATE",
    "Speech",
    "TTSError",
    "TTSSetupError",
    "VoiceInfo",
    "WordTime",
    "config",
    "default_voice",
    "provider_for",
    "providers",
    "set_providers",
    "speak",
    "voices",
]


@lru_cache
def config() -> dict[str, Any]:
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def default_voice() -> str:
    return str(config()["default_voice"])


_providers: dict[str, TTSProvider] = {}


def providers() -> dict[str, TTSProvider]:
    if not _providers:
        from aimantra.providers.tts.elevenlabs import ElevenLabsProvider
        from aimantra.providers.tts.kokoro import KokoroProvider

        s = get_settings()
        el = config()["elevenlabs"]
        _providers["kokoro"] = KokoroProvider(s.voice_models_dir / "kokoro")
        _providers["elevenlabs"] = ElevenLabsProvider(
            s.elevenlabs_api_key.get_secret_value(),
            model=str(el["model"]),
            usd_per_1k_chars=float(el["usd_per_1k_chars"]),
        )
    return _providers


def set_providers(replacement: dict[str, TTSProvider] | None) -> None:
    """For tests: fake providers, no models or network."""
    _providers.clear()
    if replacement:
        _providers.update(replacement)


def provider_for(voice_id: str) -> tuple[TTSProvider, str]:
    name, voice = parse_voice_id(voice_id)
    p = providers().get(name)
    if p is None:
        raise TTSError(f"There is no voice provider called {name!r}.")
    return p, voice


def voices() -> list[VoiceInfo]:
    out: list[VoiceInfo] = []
    for p in providers().values():
        if p.available() is None:
            out.extend(p.voices())
    return out


def speak(
    db: Session,
    *,
    text: str,
    voice_id: str,
    user_id: uuid.UUID | None = None,
    content_item_id: uuid.UUID | None = None,
    subject_type: str | None = None,
    subject_id: object | None = None,
) -> Speech:
    """Make one clip. A paid provider is refused once the month's cap is reached."""
    provider, voice = provider_for(voice_id)
    if (problem := provider.available()) is not None:
        raise TTSSetupError(problem)
    paid = provider.name != "kokoro"
    if paid:
        costs.check_budget(db)
    try:
        speech = provider.synthesize(text, voice)
    except TTSError:
        if paid:  # a failed call may still have been billed; record it at zero so it shows up
            costs.record(
                db,
                provider=provider.name,
                model=voice,
                task="voice",
                prompt_version="",
                input_tokens=0,
                output_tokens=0,
                ok=False,
                user_id=user_id,
                content_item_id=content_item_id,
                subject_type=subject_type,
                subject_id=subject_id,
                units=len(text),
                unit_kind="characters",
                usd_amount=Decimal(0),
            )
        raise
    costs.record(
        db,
        provider=speech.provider,
        model=f"{speech.model}/{speech.voice}"[:80],
        task="voice",
        prompt_version="",
        input_tokens=0,
        output_tokens=0,
        user_id=user_id,
        content_item_id=content_item_id,
        subject_type=subject_type,
        subject_id=subject_id,
        units=speech.characters,
        unit_kind="characters",
        usd_amount=speech.usd,
    )
    return speech
