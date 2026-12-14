"""One entry point for every AI call: `run(db, task=..., user=..., schema=...)`.

It picks the provider and model for the task (config/llm.yaml), loads the task's newest prompt
(prompts/<task>/v<N>.md), checks the monthly cap before a paid call, falls back from a local model to
Claude when the local one fails, and writes a `cost_entries` row for every call, failed ones too."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from aimantra.core import costs
from aimantra.core.config import get_settings
from aimantra.providers.llm.base import Image, LLMError, LLMProvider, LLMResult, Refused, T, Usage

PROMPTS = Path(__file__).resolve().parents[4] / "prompts"
_VERSION = re.compile(r"^v(\d+)\.md$")

__all__ = ["Image", "LLMError", "LLMResult", "Prompt", "Refused", "load_prompt", "providers", "run"]


@dataclass(frozen=True)
class Prompt:
    version: str  # e.g. "score_stories/v1"
    text: str


def load_prompt(task: str) -> Prompt:
    """The highest-numbered prompts/<task>/v<N>.md, without its front-matter header."""
    folder = PROMPTS / task
    files = sorted((int(m.group(1)), p) for p in folder.glob("v*.md") if (m := _VERSION.match(p.name)))
    if not files:
        raise LLMError(f"no prompt file for task {task!r}")
    n, path = files[-1]
    text = path.read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("---", 2)[2]
    return Prompt(f"{task}/v{n}", text.strip())


# Providers are created lazily and can be replaced in tests (a fake provider; no network).
_providers: dict[str, LLMProvider] = {}


def providers() -> dict[str, LLMProvider]:
    if not _providers:
        from aimantra.providers.llm.claude import ClaudeProvider
        from aimantra.providers.llm.ollama import OllamaProvider

        _providers["claude"] = ClaudeProvider()
        _providers["ollama"] = OllamaProvider(get_settings().ollama_url)
    return _providers


def set_providers(replacement: dict[str, LLMProvider] | None) -> None:
    _providers.clear()
    if replacement:
        _providers.update(replacement)


@lru_cache
def _routes() -> dict[str, Any]:
    return costs.llm_config()


def route_for(task: str) -> dict[str, Any]:
    cfg = _routes()
    r = dict(cfg["routes"][task])
    if task in cfg.get("claude_only", []) and r["provider"] != "claude":
        # safety checks and research can't be moved off Claude by config
        r = dict(cfg.get("claude_defaults", {}).get(task, cfg["claude_fallback"]))
    return r


def _record(db: Session, **kw: Any) -> Decimal:
    """Write one ledger row in its own transaction, committed at once: the call has been paid for, so
    its row must survive whatever the caller's transaction does next (a rollback, a crash)."""
    with Session(db.get_bind()) as ledger:
        entry = costs.record(ledger, **kw)
        ledger.commit()
        return entry.cost_inr


def _record_usage(
    db: Session, provider: str, model: str, usage: Usage, attempts: list[tuple[str, Usage]], **kw: Any
) -> Decimal:
    """One row per model that ran (a server-side refusal fallback can add a second model)."""
    parts = attempts or [(model, usage)]
    return sum(
        (
            _record(
                db,
                provider=provider,
                model=m,
                input_tokens=u.input_tokens,
                output_tokens=u.output_tokens,
                cache_write_tokens=u.cache_write_tokens,
                cache_read_tokens=u.cache_read_tokens,
                web_searches=u.web_searches,
                **kw,
            )
            for m, u in parts
        ),
        Decimal(0),
    )


def run(
    db: Session,
    *,
    task: str,
    user_text: str,
    schema: type[T],
    system_extra: str = "",
    user_id: Any = None,
    subject_type: str | None = None,
    subject_id: object | None = None,
    content_item_id: Any = None,
    images: tuple[Image, ...] = (),
) -> LLMResult[T]:
    """Call the model routed for `task`. Raises LLMError (or Refused) when no usable answer came back,
    and BudgetExceeded before a paid call once the monthly cap is reached."""
    prompt = load_prompt(task)
    system = prompt.text + (f"\n\n{system_extra}" if system_extra else "")
    attempts = [route_for(task)]
    if attempts[0]["provider"] != "claude":
        attempts.append(dict(_routes()["claude_fallback"]))
    notes: list[str] = []
    spent = Decimal(0)
    last: LLMError | None = None
    for r in attempts:
        if r["provider"] == "claude":
            costs.check_budget(db)
        provider = providers()[r["provider"]]
        record = dict(
            task=task,
            prompt_version=prompt.version,
            user_id=user_id,
            subject_type=subject_type,
            subject_id=subject_id,
            content_item_id=content_item_id,
        )
        try:
            result = provider.generate_structured(
                system=system,
                user=user_text,
                schema=schema,
                model=r["model"],
                effort=r.get("effort", "low"),
                tools=tuple(r.get("tools", ())),
                max_tokens=r.get("max_tokens"),
                images=images,
            )
        except LLMError as e:
            usage: Usage = getattr(e, "usage", Usage())
            spent += _record_usage(
                db, r["provider"], r["model"], usage, getattr(e, "attempts", []), ok=False, **record
            )
            last = e
            if isinstance(e, Refused):
                raise
            notes.append(f"{r['provider']}:{r['model']} failed ({e}); fell back")
            continue
        spent += _record_usage(db, result.provider, result.model, result.usage, result.attempts, **record)
        result.prompt_version, result.task, result.notes, result.cost_inr = prompt.version, task, notes, spent
        return result
    raise last or LLMError(f"no model answered for {task}")
