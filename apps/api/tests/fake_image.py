"""A fake picture provider (no network, no model): a flat PNG whose colour follows the seed."""

from __future__ import annotations

import io

from PIL import Image

from aimantra.providers.image import Generated, ImageError


class FakeImage:
    name = "local"
    model = "fake-picture-model"

    def __init__(self) -> None:
        self.problem_text: str | None = None
        self.fail_with: str | None = None
        self.calls: list[tuple[str, int, int, int]] = []

    def problem(self) -> str | None:
        return self.problem_text

    def generate(self, prompt: str, *, width: int, height: int, seed: int) -> Generated:
        self.calls.append((prompt, width, height, seed))
        if self.fail_with:
            raise ImageError(self.fail_with)
        out = io.BytesIO()
        Image.new("RGB", (width, height), (seed % 256, (seed // 256) % 256, 120)).save(out, "PNG")
        return Generated(
            data=out.getvalue(), provider=self.name, model=self.model, licence="Fake, for tests", seconds=0.1
        )
