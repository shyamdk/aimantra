"""Talking to the renderer service (apps/renderer/server.mjs): its version and settings, and one render.
Replaceable in tests (a fake that writes a small video with FFmpeg; no Chromium)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from aimantra.core.config import get_settings

START_HINT = (
    "The renderer isn't running. In studio it starts with the other services (make studio-up); "
    "in dev run `make dev`."
)
RENDER_TIMEOUT_S = 3600.0


class RendererError(Exception):
    """A render that couldn't be made, in words a person can act on."""


@dataclass(frozen=True)
class Info:
    version: str
    build: str
    settings: dict[str, Any]

    @property
    def label(self) -> str:
        return f"{self.version}+{self.build}"


@dataclass(frozen=True)
class Result:
    ms: int
    frames: int
    layout: dict[str, Any] = field(default_factory=dict)


class Renderer(Protocol):
    def info(self) -> Info: ...

    def render(self, *, output: str, props: dict[str, Any]) -> Result: ...


class HttpRenderer:
    def __init__(self, url: str) -> None:
        self.url = url.rstrip("/")

    def info(self) -> Info:
        try:
            r = httpx.get(f"{self.url}/health", timeout=3.0)
            r.raise_for_status()
            body = r.json()
        except (httpx.HTTPError, ValueError):
            raise RendererError(START_HINT) from None
        if "build" not in body:
            raise RendererError("The renderer is out of date; restart it with this version of AI Mantra.")
        return Info(version=str(body["version"]), build=str(body["build"]), settings=dict(body["settings"]))

    def render(self, *, output: str, props: dict[str, Any]) -> Result:
        try:
            r = httpx.post(
                f"{self.url}/render",
                json={"id": "Video", "output": output, "props": props},
                timeout=httpx.Timeout(RENDER_TIMEOUT_S, connect=5.0),
            )
        except httpx.TimeoutException:
            raise RendererError("The render took longer than an hour and was stopped.") from None
        except httpx.HTTPError:
            raise RendererError(START_HINT) from None
        if r.status_code == 409:
            raise RendererError("The renderer is busy with another render; try again in a minute.")
        if r.status_code != 200:
            try:
                why = str(r.json().get("error", ""))
            except ValueError:
                why = r.text
            raise RendererError(f"The renderer couldn't make the video: {why[:500] or r.status_code}")
        body = r.json()
        return Result(ms=int(body["ms"]), frames=int(body["frames"]), layout=dict(body.get("layout") or {}))


_renderer: Renderer | None = None


def renderer() -> Renderer:
    global _renderer
    if _renderer is None:
        _renderer = HttpRenderer(get_settings().renderer_url)
    return _renderer


def set_renderer(r: Renderer | None) -> None:
    """Tests swap in a fake; None goes back to the configured one."""
    global _renderer
    _renderer = r
