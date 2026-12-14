"""Claude adapter on the official `anthropic` SDK: structured output via `messages.parse`, the system
prompt cached, refusals raised as `Refused`. The SDK retries transient errors itself.

Calls with web tools (research) or on Opus take the long path: streamed (they can run for minutes),
resumed when the server pauses a long tool turn (`pause_turn`), and with the server-side refusal
fallback on, so a classifier decline is retried on the model the API picks; each model that ran is
reported separately so it is billed at its own price."""

from __future__ import annotations

import base64
import time
from typing import Any, Literal, cast

import anthropic

from aimantra.providers.llm.base import Image, LLMError, LLMResult, Refused, T, Usage

TIMEOUT_S = 60.0
LONG_TIMEOUT_S = 900.0  # a research turn with searches can take several minutes
MAX_RETRIES = 2
MAX_TOKENS = 8000  # thinking counts toward this; our short outputs are small JSON
LONG_MAX_TOKENS = 32000
MAX_RESUMES = 5
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Never used to get round a paywall or a login (docs/02 F5): blocked for both web tools.
BLOCKED_DOMAINS = [
    "archive.ph",
    "archive.today",
    "archive.is",
    "12ft.io",
    "removepaywall.com",
    "smry.ai",
    "paywallbuster.com",
    "bypasspaywalls.com",
]
WEB_TOOLS: dict[str, dict[str, Any]] = {
    "web_search": {"type": "web_search_20260318", "name": "web_search", "max_uses": 8},
    "web_fetch": {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 12},
}


def _usage(u: Any) -> Usage:
    server = getattr(u, "server_tool_use", None)
    return Usage(
        input_tokens=u.input_tokens or 0,
        output_tokens=u.output_tokens or 0,
        cache_write_tokens=u.cache_creation_input_tokens or 0,
        cache_read_tokens=u.cache_read_input_tokens or 0,
        web_searches=(getattr(server, "web_search_requests", 0) or 0) if server else 0,
        web_fetches=(getattr(server, "web_fetch_requests", 0) or 0) if server else 0,
    )


def _content(user: str, images: tuple[Image, ...]) -> str | list[dict[str, Any]]:
    """The user turn: plain text, or the images first and then the text (the order Claude reads best)."""
    if not images:
        return user
    blocks: list[dict[str, Any]] = [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": i.media_type,
                "data": base64.b64encode(i.data).decode(),
            },
        }
        for i in images
    ]
    return [*blocks, {"type": "text", "text": user}]


class ClaudeProvider:
    name = "claude"

    def __init__(self, client: Any | None = None):
        # zero-argument client: ANTHROPIC_API_KEY, or an `ant auth login` profile on this machine
        self.client = client or anthropic.Anthropic(timeout=TIMEOUT_S, max_retries=MAX_RETRIES)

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
        content = _content(user, images)
        if tools or model.startswith("claude-opus"):
            return self._long(system, content, schema, model, effort, tools, max_tokens or LONG_MAX_TOKENS)
        started = time.monotonic()
        with _errors():
            response = self.client.messages.parse(
                model=model,
                max_tokens=max_tokens or MAX_TOKENS,
                # stable instructions first and cached; the per-call data goes in the user turn
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=cast(Any, [{"role": "user", "content": content}]),
                output_config=cast(Any, {"effort": effort}),  # effort is checked by config
                output_format=schema,
            )
        return _result(response, model, _usage(response.usage), [], started, self.name)

    def _long(
        self,
        system: str,
        user: str | list[dict[str, Any]],
        schema: type[T],
        model: str,
        effort: str,
        tools: tuple[str, ...],
        max_tokens: int,
    ) -> LLMResult[T]:
        started = time.monotonic()
        tool_defs = [{**WEB_TOOLS[t], "blocked_domains": BLOCKED_DOMAINS} for t in tools]
        messages: list[dict[str, Any]] = [{"role": "user", "content": user}]
        total = Usage()
        attempts: dict[str, Usage] = {}
        response: Any = None
        container: str | None = None
        for _ in range(MAX_RESUMES + 1):
            kwargs: dict[str, Any] = dict(
                model=model,
                max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                output_config={"effort": effort},
                output_format=schema,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                timeout=LONG_TIMEOUT_S,
            )
            if tool_defs:
                kwargs["tools"] = tool_defs
            if container:
                kwargs["container"] = container
            with _errors(), self.client.beta.messages.stream(**kwargs) as stream:
                response = stream.get_final_message()
            u = _usage(response.usage)
            total = total + u
            for model_used, part in _iterations(response, u):
                attempts[model_used] = attempts.get(model_used, Usage()) + part
            if getattr(response, "container", None) is not None:
                container = response.container.id
            if response.stop_reason != "pause_turn":
                break
            # resume: send the paused turn back unchanged; the server carries on where it stopped
            messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason == "pause_turn":
            err = LLMError("Claude's research turn was still paused after 5 resumes")
            raise _with_usage(err, model, total, list(attempts.items()))
        breakdown = list(attempts.items()) if len(attempts) > 1 else []
        return _result(response, model, total, breakdown, started, self.name)


def _iterations(response: Any, top: Usage) -> list[tuple[str, Usage]]:
    """Per-model usage when a fallback ran (usage.iterations); otherwise the top-level usage."""
    its = getattr(response.usage, "iterations", None) or []
    out = [
        (getattr(i, "model", None) or response.model, _usage(i)) for i in its if hasattr(i, "input_tokens")
    ]
    if not out:
        return [(response.model, top)]
    # web tool counts are only reported at the top level: put them on the model that answered
    model, last = out[-1]
    out[-1] = (model, last + Usage(web_searches=top.web_searches, web_fetches=top.web_fetches))
    return out


class _errors:
    """Map SDK errors to LLMError with a message a person can act on."""

    def __enter__(self) -> None:
        return None

    def __exit__(
        self, kind: type[BaseException] | None, e: BaseException | None, tb: object
    ) -> Literal[False]:
        if e is None:
            return False
        if isinstance(e, anthropic.AuthenticationError):
            raise LLMError("Claude rejected the API key (check ANTHROPIC_API_KEY)") from e
        if isinstance(e, anthropic.RateLimitError):
            raise LLMError("Claude is rate-limiting us; try again shortly") from e
        if isinstance(e, anthropic.BadRequestError):
            raise LLMError(f"Claude refused the request as invalid: {e.message}") from e
        if isinstance(e, anthropic.APIStatusError):
            raise LLMError(f"Claude API error {e.status_code}") from e
        if isinstance(e, anthropic.APIConnectionError):
            raise LLMError("couldn't reach the Claude API") from e
        return False


def _result(
    response: Any, model: str, usage: Usage, attempts: list[tuple[str, Usage]], started: float, name: str
) -> LLMResult[Any]:
    if response.stop_reason == "refusal":
        details = response.stop_details
        err = Refused("Claude declined this request", getattr(details, "category", None))
        raise _with_usage(err, model, usage, attempts)
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        err2 = LLMError("Claude's answer was cut off or didn't match the schema")
        raise _with_usage(err2, model, usage, attempts)
    text = next((str(getattr(b, "text", "")) for b in reversed(response.content) if b.type == "text"), "")
    return LLMResult(
        parsed=response.parsed_output,
        provider=name,
        model=response.model,
        usage=usage,
        latency_ms=int((time.monotonic() - started) * 1000),
        raw_text=text,
        attempts=attempts,
    )


def _with_usage(
    err: LLMError, model: str, usage: Usage, attempts: list[tuple[str, Usage]] | None = None
) -> LLMError:
    """A failed call still costs money: carry the usage so it is recorded."""
    err.model = model  # type: ignore[attr-defined]
    err.usage = usage  # type: ignore[attr-defined]
    err.attempts = attempts or []  # type: ignore[attr-defined]
    return err
