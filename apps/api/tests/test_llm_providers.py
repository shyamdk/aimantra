"""F4: the Claude and Ollama adapters behind LLMProvider, with a stand-in SDK client and a mock HTTP
transport. No network."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy.orm import Session

from aimantra.providers.llm import load_prompt
from aimantra.providers.llm.base import LLMError, Refused, Usage
from aimantra.providers.llm.claude import ClaudeProvider
from aimantra.providers.llm.ollama import OllamaProvider


class Answer(BaseModel):
    value: int


def _response(**kw: Any) -> SimpleNamespace:
    base: dict[str, Any] = dict(
        usage=SimpleNamespace(
            input_tokens=900, output_tokens=120, cache_creation_input_tokens=600, cache_read_input_tokens=0
        ),
        stop_reason="end_turn",
        stop_details=None,
        parsed_output=Answer(value=7),
        content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text='{"value": 7}')],
        model="claude-haiku-5-5",
    )
    return SimpleNamespace(**{**base, **kw})


class FakeClient:
    def __init__(self, result: Any):
        self.result = result
        self.kwargs: dict[str, Any] = {}
        self.messages = SimpleNamespace(parse=self.parse)

    def parse(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_claude_caches_the_system_prompt_and_reads_usage() -> None:
    client = FakeClient(_response())
    out = ClaudeProvider(client).generate_structured(
        system="rules", user="data", schema=Answer, model="claude-haiku-5-5", effort="low"
    )
    assert out.parsed == Answer(value=7) and out.raw_text == '{"value": 7}'
    assert out.usage == Usage(900, 120, 600, 0)
    k = client.kwargs
    assert k["system"] == [{"type": "text", "text": "rules", "cache_control": {"type": "ephemeral"}}]
    assert k["messages"] == [{"role": "user", "content": "data"}]
    assert k["output_config"] == {"effort": "low"} and k["output_format"] is Answer
    assert not {"temperature", "top_p", "top_k", "thinking"} & set(k)  # rejected by the current API


def test_claude_refusals_and_cut_offs_raise_with_their_usage() -> None:
    refused = _response(
        stop_reason="refusal", stop_details=SimpleNamespace(category="cyber"), parsed_output=None
    )
    with pytest.raises(Refused) as e:
        ClaudeProvider(FakeClient(refused)).generate_structured(
            system="s", user="u", schema=Answer, model="claude-haiku-5-5", effort="low"
        )
    assert e.value.category == "cyber" and e.value.usage.input_tokens == 900  # type: ignore[attr-defined]

    for bad in (_response(stop_reason="max_tokens"), _response(parsed_output=None)):
        with pytest.raises(LLMError, match="cut off or didn't match"):
            ClaudeProvider(FakeClient(bad)).generate_structured(
                system="s", user="u", schema=Answer, model="claude-haiku-5-5", effort="low"
            )


@pytest.mark.parametrize(
    ("status", "error", "message"),
    [
        (401, anthropic.AuthenticationError, "API key"),
        (429, anthropic.RateLimitError, "rate-limiting"),
        (400, anthropic.BadRequestError, "invalid"),
        (529, anthropic.APIStatusError, "error 529"),
    ],
)
def test_claude_api_errors_become_llm_errors(status: int, error: type[Exception], message: str) -> None:
    response = httpx.Response(status, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    exc = error("nope", response=response, body=None)  # type: ignore[call-arg]
    with pytest.raises(LLMError, match=message):
        ClaudeProvider(FakeClient(exc)).generate_structured(
            system="s", user="u", schema=Answer, model="claude-haiku-5-5", effort="low"
        )


def _ollama(handler: Any) -> OllamaProvider:
    return OllamaProvider("http://127.0.0.1:11434/", transport=httpx.MockTransport(handler))


def test_ollama_forces_the_schema_and_validates_the_answer() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content), path=request.url.path)
        return httpx.Response(
            200, json={"message": {"content": '{"value": 3}'}, "prompt_eval_count": 50, "eval_count": 9}
        )

    out = _ollama(handler).generate_structured(
        system="rules", user="data", schema=Answer, model="gpt-oss:20b", effort="low"
    )
    assert out.parsed == Answer(value=3) and out.provider == "ollama"
    assert out.usage == Usage(input_tokens=50, output_tokens=9)
    assert seen["path"] == "/api/chat" and seen["format"] == Answer.model_json_schema()
    assert seen["stream"] is False and seen["options"] == {"temperature": 0} and seen["think"] == "low"
    assert seen["messages"][0] == {"role": "system", "content": "rules"}

    seen.clear()
    _ollama(handler).generate_structured(
        system="s", user="u", schema=Answer, model="gemma4:26b", effort="low"
    )
    assert seen["model"] == "gemma4:26b" and "think" not in seen  # only gpt-oss takes a reasoning level


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={"message": {"content": '{"value": "many"}'}}),
        httpx.Response(200, text="<html>"),
        httpx.Response(404, json={"error": "model not found"}),
    ],
    ids=["wrong-schema", "not-json", "missing-model"],
)
def test_ollama_failures_are_llm_errors(response: httpx.Response) -> None:
    with pytest.raises(LLMError):
        _ollama(lambda request: response).generate_structured(
            system="s", user="u", schema=Answer, model="qwen3.8:27b", effort="low"
        )


def test_ollama_unreachable_is_an_llm_error() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(LLMError, match="unreachable"):
        _ollama(down).generate_structured(system="s", user="u", schema=Answer, model="m", effort="low")
    assert _ollama(down).available() == []


def test_ollama_timeout_says_so() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    with pytest.raises(LLMError, match="took longer than 300 s"):
        _ollama(slow).generate_structured(system="s", user="u", schema=Answer, model="m", effort="low")


def test_prompts_load_the_newest_version_without_front_matter() -> None:
    for task in ("safety_screen", "score_stories", "same_story", "topic_brief"):
        p = load_prompt(task)
        assert p.version == f"{task}/v1" and not p.text.startswith("---") and "task:" not in p.text[:40]
    with pytest.raises(LLMError):
        load_prompt("no_such_task")


# ---------------------------------------------------------------- the long path (research, F5)


class FakeStreams:
    """client.beta.messages.stream(...) returning queued final messages, one per call."""

    def __init__(self, *finals: Any):
        self.finals = list(finals)
        self.calls: list[dict[str, Any]] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self.stream))

    def stream(self, **kwargs: Any) -> Any:
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        final = self.finals.pop(0)
        outer = self

        class _S:
            def __enter__(self) -> Any:
                return SimpleNamespace(get_final_message=lambda: final)

            def __exit__(self, *a: object) -> None:
                outer.closed = True

        return _S()


def _usage_ns(i: int, o: int, searches: int = 0, **kw: Any) -> SimpleNamespace:
    return SimpleNamespace(
        input_tokens=i,
        output_tokens=o,
        cache_creation_input_tokens=0,
        cache_read_input_tokens=0,
        server_tool_use=SimpleNamespace(web_search_requests=searches, web_fetch_requests=1),
        **kw,
    )


def test_research_streams_with_web_tools_resumes_paused_turns_and_adds_up_usage() -> None:
    paused = _response(
        stop_reason="pause_turn",
        parsed_output=None,
        content=[SimpleNamespace(type="server_tool_use")],
        usage=_usage_ns(1000, 100, searches=3),
        container=SimpleNamespace(id="cont_1"),
        model="claude-opus-5-5",
    )
    done = _response(usage=_usage_ns(2000, 400, searches=2), model="claude-opus-5-5", container=None)
    client = FakeStreams(paused, done)
    out = ClaudeProvider(client).generate_structured(
        system="s",
        user="u",
        schema=Answer,
        model="claude-opus-5-5",
        effort="high",
        tools=("web_search", "web_fetch"),
    )
    assert out.parsed.value == 7 and out.attempts == []
    assert out.usage.input_tokens == 3000 and out.usage.web_searches == 5 and out.usage.web_fetches == 2
    first, second = client.calls
    assert [t["name"] for t in first["tools"]] == ["web_search", "web_fetch"]
    assert all("archive.ph" in t["blocked_domains"] for t in first["tools"])  # no paywall-bypass sites
    assert first["fallbacks"] == "default" and first["betas"] == ["server-side-fallback-2026-07-01"]
    assert "tool_choice" not in first  # Opus 5.5 rejects a forced tool choice
    assert second["container"] == "cont_1"
    assert second["messages"][-1] == {"role": "assistant", "content": paused.content}  # sent back unchanged


def test_research_reports_each_model_when_a_refusal_fallback_ran() -> None:
    its = [
        SimpleNamespace(model="claude-opus-5-5", **vars(_usage_ns(500, 0))),
        SimpleNamespace(model="claude-opus-5", **vars(_usage_ns(1500, 300))),
    ]
    final = _response(usage=_usage_ns(2000, 300, searches=2, iterations=its), model="claude-opus-5")
    out = ClaudeProvider(FakeStreams(final)).generate_structured(
        system="s", user="u", schema=Answer, model="claude-opus-5-5", effort="high", tools=("web_search",)
    )
    assert out.model == "claude-opus-5"
    assert [(m, u.input_tokens, u.web_searches) for m, u in out.attempts] == [
        ("claude-opus-5-5", 500, 0),
        ("claude-opus-5", 1500, 2),  # searches go on the model that answered
    ]


def test_research_still_paused_after_the_resume_limit_is_an_error_with_its_cost() -> None:
    paused = _response(
        stop_reason="pause_turn", parsed_output=None, content=[], usage=_usage_ns(100, 10, searches=1),
        container=None, model="claude-opus-5-5",
    )  # fmt: skip
    client = FakeStreams(*[paused] * 6)
    with pytest.raises(LLMError, match="still paused") as e:
        ClaudeProvider(client).generate_structured(
            system="s", user="u", schema=Answer, model="claude-opus-5-5", effort="high", tools=("web_search",)
        )
    assert len(client.calls) == 6 and e.value.usage.web_searches == 6  # type: ignore[attr-defined]


def test_web_searches_are_charged_on_top_of_tokens(db: Session) -> None:
    from aimantra.core import costs

    kw: dict[str, Any] = dict(
        provider="claude", model="claude-opus-5-5", task="t", prompt_version="v1", input_tokens=1000,
        output_tokens=100,
    )  # fmt: skip
    plain = costs.record(db, **kw)
    searched = costs.record(db, **kw, web_searches=5)
    assert searched.web_searches == 5
    assert searched.usd_amount - plain.usd_amount == Decimal("0.05")  # US$0.01 a search
