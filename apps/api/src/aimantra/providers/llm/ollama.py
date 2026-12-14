"""Local model adapter for Ollama (runs natively on the host for Metal acceleration; reached on
127.0.0.1, or host.docker.internal from studio's containers). Output is forced to the JSON schema
with Ollama's `format` field and then validated again here. Costs ₹0."""

from __future__ import annotations

import time
from typing import Any

import httpx
from pydantic import ValidationError

from aimantra.providers.llm.base import Image, LLMError, LLMResult, T, Usage

TIMEOUT = httpx.Timeout(300.0, connect=5.0)  # a cold model load can take a while
KEEP_ALIVE = "5m"  # unload after 5 idle minutes, so memory is free for renders
THINK = {"low": "low", "medium": "medium", "high": "high"}


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(timeout=TIMEOUT, transport=transport, trust_env=False)

    def generate_structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        model: str,
        effort: str,
        tools: tuple[str, ...] = (),
        max_tokens: int | None = None,
        images: tuple[Image, ...] = (),
    ) -> LLMResult[T]:
        if tools:
            raise LLMError("local models can't search or fetch the web")
        if images:
            raise LLMError("local models aren't used for images")
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "format": schema.model_json_schema(),
            "stream": False,
            "keep_alive": KEEP_ALIVE,
            "options": {"temperature": 0},
        }
        if model.startswith("gpt-oss"):
            body["think"] = THINK.get(effort, "low")  # gpt-oss takes a reasoning level
        started = time.monotonic()
        try:
            r = self.client.post(f"{self.base_url}/api/chat", json=body)
        except httpx.TimeoutException as e:
            raise LLMError(f"{model} took longer than {TIMEOUT.read:.0f} s to answer") from e
        except httpx.HTTPError as e:
            raise LLMError(f"local model server unreachable at {self.base_url}") from e
        if r.status_code != 200:
            raise LLMError(f"local model server answered {r.status_code}")
        try:
            data = r.json()
        except ValueError as e:
            raise LLMError("local model server sent something that isn't JSON") from e
        text = str((data.get("message") or {}).get("content", ""))
        usage = Usage(
            input_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=int(data.get("eval_count") or 0),
        )
        try:
            parsed = schema.model_validate_json(text)
        except ValidationError as e:
            raise LLMError(f"{model} returned output that doesn't match the schema") from e
        return LLMResult(
            parsed=parsed,
            provider=self.name,
            model=model,
            usage=usage,
            latency_ms=int((time.monotonic() - started) * 1000),
            raw_text=text,
        )

    def available(self) -> list[str]:
        try:
            r = self.client.get(f"{self.base_url}/api/tags", timeout=3.0)
            return [m["name"] for m in r.json().get("models", [])]
        except (httpx.HTTPError, ValueError, KeyError):
            return []
