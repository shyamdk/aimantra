"""Download the free Kokoro voice model and its English voices (F8, D33) into <dest>/kokoro.

Usage: python3 scripts/fetch_voice_models.py <models dir>      (`make voice-models` calls this)

Standard library only. The model comes from a pinned revision and its SHA-256 is checked; files that
are already there and correct are skipped. About 330 MB, once. Apache-2.0 licensed."""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

REPO = "onnx-community/Kokoro-82M-v1.0-ONNX-timestamped"
REVISION = "dd4401a9add81ac692d20e240d22ec9dda82cc29"  # keep in step with providers/tts/kokoro.py
MODEL_SHA256 = "651ea8291843a92276a4a003581a215cb07d15e47dde6fcfb1b768f9a1682054"
VOICES = (
    "af_alloy af_aoede af_bella af_heart af_jessica af_kore af_nicole af_nova af_river af_sarah af_sky "
    "am_adam am_echo am_eric am_fenrir am_liam am_michael am_onyx am_puck am_santa "
    "bf_alice bf_emma bf_isabella bf_lily bm_daniel bm_fable bm_george bm_lewis"
).split()
VOICE_BYTES = 510 * 256 * 4  # every voice file is a 510 x 256 float32 table


def url(path: str) -> str:
    return f"https://huggingface.co/{REPO}/resolve/{REVISION}/{path}"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(src: str, dst: Path) -> None:
    tmp = dst.with_suffix(dst.suffix + ".part")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(src, timeout=60) as r, tmp.open("wb") as f:  # noqa: S310 - fixed https URL
        while block := r.read(1 << 20):
            f.write(block)
    tmp.replace(dst)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    root = Path(sys.argv[1]).expanduser().resolve() / "kokoro"
    model = root / "model.onnx"
    if model.is_file() and sha256(model) == MODEL_SHA256:
        print(f"model: already there ({model})")
    else:
        print(f"model: downloading about 330 MB to {model} …", flush=True)
        fetch(url("onnx/model.onnx"), model)
        if sha256(model) != MODEL_SHA256:
            model.unlink()
            print("model: checksum didn't match; deleted. Try again, or check the pinned revision.")
            return 1
        print("model: ok")
    got = 0
    for v in VOICES:
        dst = root / "voices" / f"{v}.bin"
        if dst.is_file() and dst.stat().st_size == VOICE_BYTES:
            continue
        fetch(url(f"voices/{v}.bin"), dst)
        if dst.stat().st_size != VOICE_BYTES:
            dst.unlink()
            print(f"voice {v}: unexpected size; deleted")
            return 1
        got += 1
    print(f"voices: {len(VOICES)} ready ({got} downloaded) in {root / 'voices'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
