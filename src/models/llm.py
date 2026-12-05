"""LLM providers that return JSON matching a schema.

The pipeline talks to an ``LLMProvider``; adding a backend (e.g. local Gemma via Ollama)
means adding one class with ``generate_json`` and registering it in ``get_provider``.

Configuration (environment variables, never hard-coded or logged):
- ``BIOCOPILOT_LLM_PROVIDER``: ``gemini`` (default) or ``mock``
- ``BIOCOPILOT_LLM_MODEL``: model ID, default ``gemini-3.8-flash``
- ``GEMINI_API_KEY`` (or ``GOOGLE_API_KEY``, which takes precedence in the SDK)
"""

from __future__ import annotations

import copy
import json
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

ENV_PROVIDER = "BIOCOPILOT_LLM_PROVIDER"
ENV_MODEL = "BIOCOPILOT_LLM_MODEL"
API_KEY_ENV_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
DEFAULT_PROVIDER = "gemini"
DEFAULT_MODELS = {"gemini": "gemini-3.8-flash", "mock": "mock-model"}
RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """A provider call failed. ``retryable`` marks transient errors (rate limits, 5xx)."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class LLMResponse:
    text: str
    model_version: str | None = None
    usage: dict[str, int] = field(default_factory=dict)
    finish_reason: str | None = None
    latency_s: float = 0.0


class LLMProvider(Protocol):
    name: str
    model_id: str

    def generate_json(
        self,
        *,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse: ...


def inline_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Resolve local ``$ref``s into a self-contained schema (Pydantic emits ``$defs``)."""
    defs = schema.get("$defs", {})

    def resolve(node: Any, depth: int = 0) -> Any:
        if depth > 32:
            raise ValueError("schema nesting too deep (recursive $ref?)")
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].rsplit("/", 1)[-1]
                merged = {
                    **copy.deepcopy(defs[name]),
                    **{k: v for k, v in node.items() if k != "$ref"},
                }
                return resolve(merged, depth + 1)
            return {k: resolve(v, depth + 1) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [resolve(v, depth + 1) for v in node]
        return node

    return resolve(schema)


def _short(exc: BaseException, limit: int = 300) -> str:
    msg = " ".join(str(exc).split())
    return msg[:limit] + ("…" if len(msg) > limit else "")


def _usage(meta: Any) -> dict[str, int]:
    if meta is None:
        return {}
    fields = {
        "prompt_tokens": "prompt_token_count",
        "output_tokens": "candidates_token_count",
        "thinking_tokens": "thoughts_token_count",
        "cached_tokens": "cached_content_token_count",
        "total_tokens": "total_token_count",
    }
    out = {}
    for name, attr in fields.items():
        value = getattr(meta, attr, None)
        if isinstance(value, int):
            out[name] = value
    return out


class GeminiProvider:
    """Gemini through the official ``google-genai`` SDK (``pip install -e ".[llm]"``)."""

    name = "gemini"

    def __init__(
        self,
        model_id: str = DEFAULT_MODELS["gemini"],
        *,
        client: Any = None,
        max_retries: int = 3,
        backoff: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.model_id = model_id
        self.max_retries = max_retries
        self.backoff = backoff
        self._sleep = sleep
        if client is None:
            if not any(os.environ.get(v) for v in API_KEY_ENV_VARS):
                raise LLMError(
                    "No Gemini API key: set GEMINI_API_KEY in your environment "
                    "(see .env.example). Keys are never read from files in the repo."
                )
            try:
                from google import genai  # optional dependency
            except ImportError as e:
                raise LLMError('google-genai is not installed: pip install -e ".[llm]"') from e
            client = genai.Client()  # reads the key from the environment
        self._client = client

    def generate_json(
        self,
        *,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        config: dict[str, Any] = {
            "system_instruction": system,
            "response_mime_type": "application/json",
            "response_json_schema": schema,
        }
        if temperature is not None:
            config["temperature"] = temperature
        if max_output_tokens is not None:
            config["max_output_tokens"] = max_output_tokens

        for attempt in range(self.max_retries + 1):
            start = time.perf_counter()
            try:
                resp = self._client.models.generate_content(
                    model=self.model_id, contents=prompt, config=config
                )
            except Exception as e:  # SDK and transport errors vary; classify by status code
                code = getattr(e, "code", None) or getattr(e, "status_code", None)
                transient = code in RETRY_STATUS or isinstance(e, (ConnectionError, TimeoutError))
                if transient and attempt < self.max_retries:
                    self._sleep(self.backoff * 2**attempt)
                    continue
                label = f" {code}" if code else ""
                raise LLMError(f"Gemini API error{label}: {_short(e)}", retryable=transient) from e
            latency = time.perf_counter() - start
            finish = None
            candidates = getattr(resp, "candidates", None) or []
            if candidates:
                reason = getattr(candidates[0], "finish_reason", None)
                finish = getattr(reason, "name", None) or (str(reason) if reason else None)
            try:
                text = resp.text
            except Exception as e:  # e.g. blocked response with no text part
                raise LLMError(f"Gemini returned no text ({finish}): {_short(e)}") from e
            if not text:
                raise LLMError(f"Gemini returned an empty response (finish_reason={finish})")
            return LLMResponse(
                text=text,
                model_version=getattr(resp, "model_version", None),
                usage=_usage(getattr(resp, "usage_metadata", None)),
                finish_reason=finish,
                latency_s=latency,
            )
        raise RuntimeError("unreachable")


class MockLLMProvider:
    """Offline provider for tests and dry runs.

    ``responses`` are returned in order (the last one repeats); each may be a JSON
    string, a dict or Pydantic model (serialized to JSON), or an exception to raise.
    ``responder(system, prompt)`` computes the response instead. Calls are recorded.
    """

    name = "mock"

    def __init__(
        self,
        responses: Sequence[Any] | None = None,
        *,
        responder: Callable[[str, str], Any] | None = None,
        model_id: str = DEFAULT_MODELS["mock"],
    ):
        self.model_id = model_id
        self._responses = list(responses or [])
        self._responder = responder
        self.calls: list[dict[str, Any]] = []

    def generate_json(
        self,
        *,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema})
        if self._responder is not None:
            item = self._responder(system, prompt)
        elif self._responses:
            item = self._responses[min(len(self.calls), len(self._responses)) - 1]
        else:
            raise LLMError("MockLLMProvider has no responses configured")
        if isinstance(item, BaseException):
            raise item
        if hasattr(item, "model_dump_json"):
            text = item.model_dump_json()
        elif isinstance(item, (dict, list)):
            text = json.dumps(item)
        else:
            text = str(item)
        return LLMResponse(
            text=text,
            model_version=self.model_id,
            usage={"prompt_tokens": len(prompt) // 4, "output_tokens": len(text) // 4},
            finish_reason="STOP",
        )


def get_provider(name: str | None = None, model: str | None = None) -> LLMProvider:
    """Provider from arguments, else ``BIOCOPILOT_LLM_PROVIDER``/``_MODEL``, else Gemini."""
    name = (name or os.environ.get(ENV_PROVIDER) or DEFAULT_PROVIDER).lower()
    if name not in DEFAULT_MODELS:
        supported = ", ".join(sorted(DEFAULT_MODELS))
        raise ValueError(f"unknown LLM provider {name!r} (supported: {supported})")
    model = model or os.environ.get(ENV_MODEL) or DEFAULT_MODELS[name]
    if name == "gemini":
        return GeminiProvider(model)
    from src.pipelines.schemas import empty_llm_report

    canned = empty_llm_report(
        "Mock report: no LLM was called.", "Generated by the mock provider for a dry run."
    )
    return MockLLMProvider([canned], model_id=model)
