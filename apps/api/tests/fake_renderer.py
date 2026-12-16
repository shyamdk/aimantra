"""A fake renderer for tests: no Chromium. It writes a real (small) MP4 with FFmpeg, from the props'
duration and voice-over, so the quality checks run on a real file."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aimantra.core.storage import storage
from aimantra.render.client import Info, RendererError, Result

LAYOUT = json.loads((Path(__file__).resolve().parents[2] / "renderer/src/video/layout.json").read_text())


@dataclass
class FakeRenderer:
    build: str = "testbuild"
    settings: dict[str, Any] = field(default_factory=lambda: {"crf": 18, "concurrency": 8})
    down: bool = False  # info() and render() can't reach it
    fail_with: str | None = None  # render() raises this
    size: tuple[int, int] = (1080, 1920)
    colour: str = "0x3a5a80"
    calls: list[dict[str, Any]] = field(default_factory=list)

    def info(self) -> Info:
        if self.down:
            raise RendererError("The renderer isn't running.")
        return Info(version="0.2.0", build=self.build, settings=dict(self.settings))

    def render(self, *, output: str, props: dict[str, Any]) -> Result:
        self.calls.append({"output": output, "props": props})
        if self.down:
            raise RendererError("The renderer isn't running.")
        if self.fail_with:
            raise RendererError(self.fail_with)
        out = storage().local_path(output)
        out.parent.mkdir(parents=True, exist_ok=True)
        seconds = props["duration_ms"] / 1000
        w, h = self.size
        args = [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={self.colour}:s={w}x{h}:r=30:d={seconds}",
        ]
        if props.get("audio"):
            args += ["-i", str(storage().local_path(props["audio"])), "-af", "apad", "-shortest"]
        args += ["-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
        args += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", str(seconds), str(out)]
        subprocess.run(args, check=True, capture_output=True)  # noqa: S603 - fixed program, test only
        return Result(
            ms=1234, frames=round(seconds * 30), layout={"safe": LAYOUT["safe"], "boxes": LAYOUT["boxes"]}
        )
