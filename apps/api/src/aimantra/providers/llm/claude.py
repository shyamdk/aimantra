"""Claude adapter on the official `anthropic` SDK: structured output via `messages.parse`, the system
prompt cached, refusals raised as `Refused`. The SDK retries transient errors itself."""

from __future__ import annotations

import time
from typing import Any, cast

import anthropic

from aimantra.providers.llm.base import LLMError, LLMResult, Refused, T, Usage

TIMEOUT_S = 60.0
MAX_RETRIES = 2
MAX_TOKENS = 8000  # thinking counts toward this; our outputs are short JSON


class ClaudeProvider:
    name = "claude"

    def __init__(self, client: Any | None = None):
        # zero-argument client: ANTHROPIC_API_KEY, or an `ant auth login` profile on this machine
        self.client = client or anthropic.Anthropic(timeout=TIMEOUT_S, max_retries=MAX_RETRIES)

    def generate_structured(
        self, *, system: str, user: str, schema: type[T], model: str, effort: str
    ) -> LLMResult[T]:
        started = time.monotonic()
        try:
            response = self.client.messages.parse(
                model=model,
                max_tokens=MAX_TOKENS,
                # stable instructions first and cached; the per-call data goes in the user turn
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config=cast(Any, {"effort": effort}),  # effort is checked by config
                output_format=schema,
            )
        except anthropic.AuthenticationError as e:
            raise LLMError("Claude rejected the API key (check ANTHROPIC_API_KEY)") from e
        except anthropic.RateLimitError as e:
            raise LLMError("Claude is rate-limiting us; try again shortly") from e
        except anthropic.BadRequestError as e:
            raise LLMError(f"Claude refused the request as invalid: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude API error {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("couldn't reach the Claude API") from e
        latency = int((time.monotonic() - started) * 1000)
        u = response.usage
        usage = Usage(
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
            cache_read_tokens=u.cache_read_input_tokens or 0,
        )
        if response.stop_reason == "refusal":
            details = response.stop_details
            raise _with_usage(
                Refused("Claude declined this request", getattr(details, "category", None)), model, usage
            )
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise _with_usage(
                LLMError("Claude's answer was cut off or didn't match the schema"), model, usage
            )
        text = next((str(getattr(b, "text", "")) for b in response.content if b.type == "text"), "")
        return LLMResult(
            parsed=response.parsed_output,
            provider=self.name,
            model=response.model,
            usage=usage,
            latency_ms=latency,
            raw_text=text,
        )


def _with_usage(err: LLMError, model: str, usage: Usage) -> LLMError:
    """A failed call still costs money: carry the usage so it is recorded."""
    err.model = model  # type: ignore[attr-defined]
    err.usage = usage  # type: ignore[attr-defined]
    return err
