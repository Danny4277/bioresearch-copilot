import json
import pathlib
from types import SimpleNamespace

import pytest

from src.models.llm import (
    GeminiProvider,
    LLMError,
    MockLLMProvider,
    get_provider,
    inline_json_schema,
)
from src.pipelines.schemas import LLMReport


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def test_llm_schema_is_inlined_and_gemini_compatible():
    schema = inline_json_schema(LLMReport.model_json_schema())
    nodes = list(_walk(schema))
    assert "$defs" not in schema
    assert not any("$ref" in n or "anyOf" in n for n in nodes)
    relationship = schema["properties"]["published_evidence"]["items"]["properties"]["relationship"]
    assert relationship["enum"] == ["supports", "contradicts", "contextual", "inconclusive"]


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        item = self.outcomes.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class APIError(Exception):
    def __init__(self, code, msg="boom"):
        super().__init__(msg)
        self.code = code


def _response(text='{"ok": true}'):
    return SimpleNamespace(
        text=text,
        model_version="gemini-3.8-flash-001",
        usage_metadata=SimpleNamespace(
            prompt_token_count=100,
            candidates_token_count=20,
            thoughts_token_count=5,
            total_token_count=125,
            cached_content_token_count=None,
        ),
        candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
    )


def _provider(outcomes, **kw):
    models = FakeModels(outcomes)
    client = SimpleNamespace(models=models)
    return GeminiProvider("gemini-3.8-flash", client=client, sleep=lambda s: None, **kw), models


def test_gemini_request_and_response_fields():
    provider, models = _provider([_response()])
    out = provider.generate_json(
        system="sys", prompt="hi", schema={"type": "object"}, temperature=0.2
    )
    call = models.calls[0]
    assert call["model"] == "gemini-3.8-flash" and call["contents"] == "hi"
    assert call["config"] == {
        "system_instruction": "sys",
        "response_mime_type": "application/json",
        "response_json_schema": {"type": "object"},
        "temperature": 0.2,
    }
    assert out.text == '{"ok": true}'
    assert out.model_version == "gemini-3.8-flash-001"
    assert out.usage == {
        "prompt_tokens": 100,
        "output_tokens": 20,
        "thinking_tokens": 5,
        "total_tokens": 125,
    }
    assert out.finish_reason == "STOP"


def test_gemini_retries_transient_errors_then_succeeds():
    provider, models = _provider([APIError(429), APIError(503), _response()])
    assert provider.generate_json(system="s", prompt="p", schema={}).text
    assert len(models.calls) == 3


def test_gemini_client_error_is_not_retried():
    provider, models = _provider([APIError(400, "bad request"), _response()])
    with pytest.raises(LLMError) as info:
        provider.generate_json(system="s", prompt="p", schema={})
    assert not info.value.retryable and "400" in str(info.value)
    assert len(models.calls) == 1


def test_gemini_gives_up_after_max_retries():
    provider, _ = _provider([APIError(500)] * 3, max_retries=2)
    with pytest.raises(LLMError) as info:
        provider.generate_json(system="s", prompt="p", schema={})
    assert info.value.retryable


def test_gemini_does_not_retry_confirmed_daily_exhaustion():
    # The same 429 the retry test above does retry — the envelope is what differs.
    daily = APIError(429)
    daily.details = json.loads(
        (
            pathlib.Path(__file__).parent
            / "fixtures/gemini_errors/synthetic/429-daily-quota-failure.json"
        ).read_text()
    )
    provider, models = _provider([daily, _response()], max_retries=3)
    with pytest.raises(LLMError) as info:
        provider.generate_json(system="s", prompt="p", schema={})
    assert len(models.calls) == 1
    assert not info.value.retryable
    assert info.value.failure.kind == "daily_quota"
    assert info.value.failure.shows_reset_time
    assert provider.last_failure is info.value.failure


def test_gemini_failure_messages_are_redacted_and_bounded():
    leaky = APIError(429, "quota exceeded for key AIzaSyAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
    provider, _ = _provider([leaky], max_retries=0)
    with pytest.raises(LLMError) as info:
        provider.generate_json(system="s", prompt="p", schema={})
    message = str(info.value)
    assert "AIzaSy" not in message and "quota exceeded for key" not in message
    assert message.startswith("Gemini API error 429: ")
    assert len(message) < 400


def test_gemini_empty_text_is_an_error():
    provider, _ = _provider([_response(text="")])
    with pytest.raises(LLMError, match="empty"):
        provider.generate_json(system="s", prompt="p", schema={})


def test_gemini_without_api_key_fails_clearly(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        GeminiProvider()


def test_get_provider_reads_environment(monkeypatch):
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "mock")
    monkeypatch.setenv("BIOCOPILOT_LLM_MODEL", "my-model")
    provider = get_provider()
    assert provider.name == "mock" and provider.model_id == "my-model"
    out = provider.generate_json(system="s", prompt="p", schema={})
    LLMReport.model_validate_json(out.text)
    with pytest.raises(ValueError, match="unknown LLM provider"):
        get_provider("ollama")


def test_mock_provider_sequence_and_errors():
    mock = MockLLMProvider(["{}", {"a": 1}, LLMError("down")])
    assert mock.generate_json(system="s", prompt="p", schema={}).text == "{}"
    assert json.loads(mock.generate_json(system="s", prompt="p", schema={}).text) == {"a": 1}
    with pytest.raises(LLMError):
        mock.generate_json(system="s", prompt="p", schema={})
    assert len(mock.calls) == 3
