"""Image generation (F7, D34): one provider, replaceable in tests (a fake; no network)."""

from __future__ import annotations

from aimantra.core.config import get_settings
from aimantra.providers.image.base import Generated, ImageError, ImageProvider

__all__ = ["Generated", "ImageError", "ImageProvider", "provider", "set_provider"]

_provider: ImageProvider | None = None


def provider() -> ImageProvider:
    global _provider
    if _provider is None:
        from aimantra.providers.image.local import LocalFlux

        _provider = LocalFlux(get_settings().image_server_url)
    return _provider


def set_provider(p: ImageProvider | None) -> None:
    """Tests swap in a fake; None goes back to the configured one."""
    global _provider
    _provider = p
