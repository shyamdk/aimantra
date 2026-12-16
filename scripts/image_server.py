"""The local picture service (F7, D34): FLUX.2 [klein] 4B through mflux, on the Mac itself.

Usage (the Makefile wraps these; mflux and its model are not in any Docker image, because containers on
a Mac can't use its graphics chip):
    uv run --no-project --python 3.12 --with mflux==0.24.0 python scripts/image_server.py [--port 8189]
    ... python scripts/image_server.py --download        fetch the pinned model (about 9 GB, once)

It listens on 127.0.0.1 only. Studio's containers reach it at host.docker.internal, as they reach
Ollama. One picture at a time. The model is loaded on the first request and unloaded after two idle
minutes; before loading it asks Ollama to unload its models, because both don't fit in 24 GB together.

    GET  /health      {"ok": true, "model": ..., "loaded": bool, "busy": bool}
    POST /generate    {"prompt": str, "width": int, "height": int, "seed": int}  ->  image/png
                      (headers X-Seconds, X-Model); errors are JSON {"detail": ...} with 4xx/5xx
"""

from __future__ import annotations

import argparse
import gc
import io
import json
import queue
import sys
import threading
import time
import urllib.request
from collections.abc import Callable
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

REPO = "black-forest-labs/FLUX.2-klein-4B"
REVISION = "e7b7dc27f91deacad38e78976d1f2b499d76a294"  # pinned; spike S4 used this revision
PATTERNS = ["text_encoder/*", "tokenizer/*", "transformer/*", "vae/*", "*.json"]
MODEL_NAME = "FLUX.2 [klein] 4B"
STEPS = 4  # the distilled klein model is made for 4 steps
QUANTIZE = 8
MAX_PROMPT = 2000
MAX_SIDE = 1536


def model_dir() -> str:
    from huggingface_hub import snapshot_download

    return snapshot_download(REPO, revision=REVISION, allow_patterns=PATTERNS)


def unload_ollama(url: str) -> None:
    """Ask Ollama to free its memory; it loads its model again on its next request. Best effort."""
    try:
        with urllib.request.urlopen(f"{url}/api/ps", timeout=3) as r:  # noqa: S310 (http only: checked in main)
            running = [m["name"] for m in json.load(r).get("models", [])]
        for name in running:
            body = json.dumps({"model": name, "keep_alive": 0}).encode()
            req = urllib.request.Request(  # noqa: S310
                f"{url}/api/generate", data=body, headers={"content-type": "application/json"}
            )
            urllib.request.urlopen(req, timeout=30).close()  # noqa: S310
            print(f"asked Ollama to unload {name}", flush=True)
    except OSError as e:
        print(f"Ollama not reachable ({e}); carrying on", flush=True)


class Model:
    """The loaded model, loaded on demand and dropped after `idle` seconds without a request.

    MLX ties a model to the thread that loaded it, and the HTTP server answers each request on a new
    thread, so every load, picture and unload runs on one worker thread; requests wait their turn."""

    def __init__(self, idle: float, ollama_url: str) -> None:
        self.idle, self.ollama_url = idle, ollama_url
        self.jobs: queue.Queue[tuple[Callable[[], Any], Future[Any]]] = queue.Queue()
        self.model: Any = None
        self.last = 0.0
        self.busy = False
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        while True:
            try:
                fn, fut = self.jobs.get(timeout=10)
            except queue.Empty:
                if self.model is not None and time.time() - self.last > self.idle:
                    self._unload()
                continue
            try:
                fut.set_result(fn())
            except Exception as e:  # handed back to the request that asked
                fut.set_exception(e)

    def _run(self, fn: Callable[[], Any]) -> Any:
        fut: Future[Any] = Future()
        self.jobs.put((fn, fut))
        return fut.result()

    def _load(self) -> Any:
        if self.model is None:
            from mflux.models.common.config.model_config import ModelConfig
            from mflux.models.flux2.variants import Flux2Klein

            unload_ollama(self.ollama_url)
            t0 = time.time()
            self.model = Flux2Klein(
                model_config=ModelConfig.flux2_klein_4b(), quantize=QUANTIZE, model_path=model_dir()
            )
            print(f"model loaded in {time.time() - t0:.0f} s", flush=True)
        return self.model

    def _unload(self) -> None:
        self.model = None
        gc.collect()
        try:
            import mlx.core as mx

            mx.clear_cache()
        except (ImportError, AttributeError):
            pass
        print("model unloaded (idle)", flush=True)

    def generate(self, prompt: str, width: int, height: int, seed: int) -> tuple[bytes, float]:
        def work() -> tuple[bytes, float]:
            self.busy = True
            try:
                model = self._load()
                t0 = time.time()
                image = model.generate_image(
                    seed=seed, prompt=prompt, width=width, height=height, num_inference_steps=STEPS
                )
                buf = io.BytesIO()
                image.image.save(buf, format="PNG")
                return buf.getvalue(), time.time() - t0
            finally:
                self.busy, self.last = False, time.time()

        result: tuple[bytes, float] = self._run(work)
        return result


def check(body: dict[str, Any]) -> tuple[str, int, int, int]:
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT:
        raise ValueError(f"prompt must be 1 to {MAX_PROMPT} characters")
    sides = []
    for k in ("width", "height"):
        v = body.get(k)
        if not isinstance(v, int) or not 256 <= v <= MAX_SIDE or v % 16:
            raise ValueError(f"{k} must be a multiple of 16 between 256 and {MAX_SIDE}")
        sides.append(v)
    seed = body.get("seed", 0)
    if not isinstance(seed, int) or not 0 <= seed < 2**32:
        raise ValueError("seed must be a whole number from 0 to 2^32 - 1")
    return prompt.strip(), sides[0], sides[1], seed


def handler(model: Model) -> type[BaseHTTPRequestHandler]:
    class H(BaseHTTPRequestHandler):
        def _json(self, code: int, data: dict[str, Any]) -> None:
            raw = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path != "/health":
                return self._json(404, {"detail": "not found"})
            self._json(
                200, {"ok": True, "model": MODEL_NAME, "loaded": model.model is not None, "busy": model.busy}
            )

        def do_POST(self) -> None:
            if self.path != "/generate":
                return self._json(404, {"detail": "not found"})
            try:
                n = int(self.headers.get("content-length") or 0)
                if n > 20_000:
                    raise ValueError("request too large")
                prompt, width, height, seed = check(json.loads(self.rfile.read(n) or b"{}"))
            except (ValueError, json.JSONDecodeError) as e:
                return self._json(422, {"detail": str(e)})
            try:
                png, seconds = model.generate(prompt, width, height, seed)
            except Exception as e:  # report any model failure as a 500 the API can show
                print(f"generate failed: {e!r}", file=sys.stderr, flush=True)
                return self._json(500, {"detail": f"The picture model failed: {e}"[:500]})
            print(f"{width}x{height} seed {seed}: {seconds:.0f} s", flush=True)
            self.send_response(200)
            self.send_header("content-type", "image/png")
            self.send_header("content-length", str(len(png)))
            self.send_header("x-seconds", f"{seconds:.1f}")
            self.send_header("x-model", MODEL_NAME)
            self.end_headers()
            self.wfile.write(png)

        def log_message(self, format: str, *args: Any) -> None:  # prompts stay out of the log
            pass

    return H


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8189)
    ap.add_argument("--idle", type=float, default=120, help="seconds before the model is unloaded")
    ap.add_argument("--ollama", default="http://127.0.0.1:11434")
    ap.add_argument("--download", action="store_true", help="fetch the pinned model and exit")
    args = ap.parse_args()
    if not args.ollama.startswith(("http://", "https://")):
        ap.error("--ollama must be an http(s) address")
    if args.download:
        print(f"{MODEL_NAME} ({REPO} @ {REVISION[:8]}): {model_dir()}")
        return 0
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(Model(args.idle, args.ollama)))
    print(f"picture service on http://127.0.0.1:{args.port} ({MODEL_NAME}); Ctrl-C stops it", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
