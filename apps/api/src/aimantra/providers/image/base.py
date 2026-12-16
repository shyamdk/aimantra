"""The image-generation provider interface (docs/03 §6, F7, D34). Domain code calls
`image.provider()` and never a vendor SDK, so a paid service can replace the local model later."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class ImageError(Exception):
    """The picture couldn't be made. The message is shown to the person who asked."""


@dataclass(frozen=True)
class Generated:
    data: bytes  # PNG
    provider: str
    model: str
    licence: str  # recorded on the asset: what made it and on what terms
    seconds: float


class ImageProvider(Protocol):
    name: str
    model: str

    def problem(self) -> str | None:
        """Why it can't make pictures right now, in words a teammate can act on, or None."""
        ...

    def generate(self, prompt: str, *, width: int, height: int, seed: int) -> Generated: ...
