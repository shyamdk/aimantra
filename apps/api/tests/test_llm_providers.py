"""F4: the Claude and Ollama adapters behind LLMProvider, with a stand-in SDK client and a mock HTTP
transport. No network."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import pytest
from pydantic import BaseModel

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
