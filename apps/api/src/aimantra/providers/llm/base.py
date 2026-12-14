"""The LLM provider interface (docs/03 §6.1). Domain code calls `llm.run(...)` and never an SDK."""

from __future__ import annotations

from dataclasses import astuple, dataclass, field
from decimal import Decimal
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The call failed or returned nothing usable. Callers treat this as "no data" (or "review" for
    safety), never as a pass."""


class Refused(LLMError):
    """The model declined (stop reason `refusal`)."""

    def __init__(self, message: str, category: str | None = None):
        super().__init__(message)
        self.category = category


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    web_searches: int = 0  # billed per search on top of tokens
    web_fetches: int = 0  # no extra charge; counted for the record

    def __add__(self, other: Usage) -> Usage:
        return Usage(*(a + b for a, b in zip(astuple(self), astuple(other), strict=True)))


@dataclass(frozen=True)
class Image:
    """An image sent with the user turn (F7: safety screen and asset suggestions)."""

    media_type: str  # image/jpeg, image/png or image/webp
    data: bytes


@dataclass
class LLMResult[R: BaseModel]:
    parsed: R
    provider: str
    model: str
    usage: Usage
    latency_ms: int
    prompt_version: str = ""
    task: str = ""
    raw_text: str = ""
    notes: list[str] = field(default_factory=list)  # e.g. "fell back from ollama:gpt-oss:20b"
    cost_inr: Decimal = Decimal(0)  # every attempt of this run, failed fallbacks included (set by llm.run)
    # (model, usage) per model that ran when a server-side refusal fallback took over; empty otherwise
    attempts: list[tuple[str, Usage]] = field(default_factory=list)


class LLMProvider(Protocol):
    name: str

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
    ) -> LLMResult[T]: ...
