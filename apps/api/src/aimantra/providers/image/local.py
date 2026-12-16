"""FLUX.2 [klein] 4B through the local picture service (scripts/image_server.py, `make image-server`),
which runs on the Mac itself because containers can't use its graphics chip. Free; Apache-2.0."""

from __future__ import annotations

import httpx

from aimantra.providers.image.base import Generated, ImageError

START_HINT = "Start the picture service on the studio Mac: make image-server (first time: make image-models)."


class LocalFlux:
    name = "local"
    model = "FLUX.2 [klein] 4B"
    licence = "Generated with FLUX.2 [klein] 4B (Apache-2.0), on our own computer"

    def __init__(self, url: str, *, client: httpx.Client | None = None) -> None:
        self.url = url.rstrip("/")
        self.client = client or httpx.Client(timeout=httpx.Timeout(10, read=600))

    def problem(self) -> str | None:
        try:
            r = self.client.get(f"{self.url}/health", timeout=3)
            r.raise_for_status()
        except httpx.HTTPError:
            return f"The picture service isn't running. {START_HINT}"
        return None

    def generate(self, prompt: str, *, width: int, height: int, seed: int) -> Generated:
        try:
            r = self.client.post(
                f"{self.url}/generate",
                json={"prompt": prompt, "width": width, "height": height, "seed": seed},
            )
        except httpx.HTTPError as e:
            raise ImageError(f"The picture service didn't answer ({type(e).__name__}). {START_HINT}") from e
        if r.status_code != 200:
            try:
                detail = str(r.json().get("detail", ""))
            except ValueError:
                detail = r.text[:200]
            raise ImageError(detail or f"The picture service failed (HTTP {r.status_code}).")
        if not r.content.startswith(b"\x89PNG"):
            raise ImageError("The picture service sent something that isn't a PNG picture.")
        return Generated(
            data=r.content,
            provider=self.name,
            model=self.model,
            licence=self.licence,
            seconds=float(r.headers.get("x-seconds") or 0),
        )
