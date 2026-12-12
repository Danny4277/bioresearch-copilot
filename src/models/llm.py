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

from src.models.api_errors import NEVER_RETRY, ApiFailure, classify, redact

ENV_PROVIDER = "BIOCOPILOT_LLM_PROVIDER"
ENV_MODEL = "BIOCOPILOT_LLM_MODEL"
API_KEY_ENV_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
DEFAULT_PROVIDER = "gemini"
DEFAULT_MODELS = {"gemini": "gemini-3.8-flash", "mock": "mock-model"}
#: Per Gemini request. The first successful hosted request took 230 s.
REQUEST_TIMEOUT_S = 300.0
#: Per report, across every Gemini request it makes (retries and schema re-asks included).
GENERATION_DEADLINE_S = 420.0
#: No new request starts with less time than this left before the deadline.
MIN_ATTEMPT_S = 30.0
#: Kept for callers that import it. ``GeminiProvider`` no longer decides by status code:
#: :func:`src.models.api_errors.classify` reads the google.rpc envelope, so a 429 that is
#: established daily exhaustion is not retried even though 429 appears here.
RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class LLMError(RuntimeError):
    """A provider call failed. ``retryable`` marks transient errors (rate limits, 5xx).

    ``failure`` carries the classified :class:`~src.models.api_errors.ApiFailure` when the
    error came from the Gemini API, so callers can tell daily exhaustion from a temporary
    rate limit without parsing this message. For API errors the message is allowlisted —
    fixed text, the HTTP status and a known reason code, never upstream text — because it
    is written into the report, the provenance block and both exports.
    """

    def __init__(self, message: str, *, retryable: bool = False, failure: ApiFailure | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.failure = failure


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
        before_attempt: Callable[[], None] | None = None,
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


def _short(exc: BaseException, limit: int = 160) -> str:
    """A local SDK exception (not an API body), credential shapes masked and bounded."""
    return redact(exc, limit)


def _client_kwargs() -> dict[str, Any]:
    """Arguments for ``genai.Client()`` that pin the SDK's own retries off.

    One retry policy, ours, lives in :meth:`GeminiProvider.generate_json`. Measured against
    a mocked transport, ``google-genai`` 3.7.0 already makes a single outbound HTTP call per
    ``generate_content`` by default — the documented "retries transient errors up to four
    times" is not what the installed version does. ``attempts=1`` is therefore defensive
    pinning rather than a fix: it keeps a future SDK default from quietly nesting retries
    inside ours, which would multiply calls against a quota we are trying not to exhaust.

    Returns ``{}`` when the installed SDK has no ``HttpRetryOptions``, so an older version
    still works; the application-level policy is unaffected either way.
    """
    try:
        from google.genai.types import HttpOptions, HttpRetryOptions

        return {"http_options": HttpOptions(retry_options=HttpRetryOptions(attempts=1))}
    except Exception:  # pragma: no cover - depends on the installed SDK
        return {}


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
        max_retry_delay: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
        api_key: str | None = None,
        request_timeout_s: float = REQUEST_TIMEOUT_S,
        clock: Callable[[], float] = time.monotonic,
    ):
        """``api_key`` passes a key explicitly, for a personal key held by the caller.

        It goes straight to this provider's own ``genai.Client`` and is not stored on the
        provider, written to the environment or read from it: with an explicit key, the
        environment's ``GEMINI_API_KEY``/``GOOGLE_API_KEY`` play no part. Without one the
        key comes from the environment, as before.
        """
        self.model_id = model_id
        self.max_retries = max_retries
        self.backoff = backoff
        self.max_retry_delay = max_retry_delay
        self.request_timeout_s = request_timeout_s
        self._clock = clock
        self._sleep = sleep
        #: The last classified failure, for the UI. Reset on every failed call.
        self.last_failure: ApiFailure | None = None
        #: Where the key came from: ``"explicit"`` or ``"environment"``. Never the value.
        self.key_source = "explicit" if api_key is not None else "environment"
        if client is None and api_key is not None:
            if not api_key.strip():
                raise LLMError("The API key passed to the Gemini provider is empty.")
            try:
                from google import genai  # optional dependency
            except ImportError as e:
                raise LLMError('google-genai is not installed: pip install -e ".[llm]"') from e
            client = genai.Client(api_key=api_key, **_client_kwargs())
            self._owns_client = True
        elif client is None:
            if not any(os.environ.get(v) for v in API_KEY_ENV_VARS):
                raise LLMError(
                    "No Gemini API key: set GEMINI_API_KEY in your environment (the app "
                    "also reads .streamlit/secrets.toml; see docs/install.md)."
                )
            try:
                from google import genai  # optional dependency
            except ImportError as e:
                raise LLMError('google-genai is not installed: pip install -e ".[llm]"') from e
            client = genai.Client(**_client_kwargs())  # reads the key from the environment
            self._owns_client = True
        self._client = client

    #: True when this provider created its client and so must close it.
    _owns_client = False

    def __repr__(self) -> str:  # never the client, which holds the key
        return f"GeminiProvider(model_id={self.model_id!r}, key_source={self.key_source!r})"

    def close(self) -> None:
        """Close the client this provider created; drop the reference to it.

        A personal-key provider is closed after its one request, on success and on every
        failure path. Safe to call more than once; a closed provider cannot be used again.
        """
        client, self._client = self._client, None
        if client is not None and self._owns_client:
            close = getattr(client, "close", None)
            if callable(close):
                close()

    def __enter__(self) -> GeminiProvider:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _delay(self, attempt: int, failure: ApiFailure) -> float:
        """Seconds to wait before the next attempt.

        An upstream ``RetryInfo`` delay wins when there is one — it is the server telling us
        when to come back — bounded by ``max_retry_delay`` so a long delay cannot hang the
        app. Otherwise exponential backoff, the behaviour this provider has always had.
        """
        if failure.retry_after is not None:
            return min(max(failure.retry_after, 0.0), self.max_retry_delay)
        return min(self.backoff * 2**attempt, self.max_retry_delay)

    def generate_json(
        self,
        *,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        temperature: float | None = None,
        max_output_tokens: int | None = None,
        before_attempt: Callable[[], None] | None = None,
        deadline: float | None = None,
    ) -> LLMResponse:
        """One structured-JSON generation, retrying transient failures.

        Every request times out after ``request_timeout_s``. ``deadline`` (a ``clock()``
        time) bounds the whole call, retries and waits included: a request's timeout is cut
        to the time left, no request starts with less than ``MIN_ATTEMPT_S`` left, and no
        wait runs into that margin. A client-side timeout is not retried.
        """
        config: dict[str, Any] = {
            "system_instruction": system,
            "response_mime_type": "application/json",
            "response_json_schema": schema,
        }
        if temperature is not None:
            config["temperature"] = temperature
        if max_output_tokens is not None:
            config["max_output_tokens"] = max_output_tokens

        if self._client is None:
            raise LLMError("This Gemini provider has been closed.")
        for attempt in range(self.max_retries + 1):
            timeout = self.request_timeout_s
            if deadline is not None:
                left = deadline - self._clock()
                if left < MIN_ATTEMPT_S:
                    raise _deadline_error(attempt)
                timeout = min(timeout, left)
            # Per outbound attempt, retries included: a hosting guard (budget, kill switch)
            # may refuse this one by raising an LLMError, and then nothing is sent.
            if before_attempt is not None:
                before_attempt()
            start = time.perf_counter()
            try:
                resp = self._client.models.generate_content(
                    model=self.model_id,
                    contents=prompt,
                    config={**config, "http_options": {"timeout": int(timeout * 1000)}},
                )
            except Exception as e:  # SDK and transport errors vary; the envelope decides
                failure = classify(e)
                self.last_failure = failure
                retry = (
                    failure.retryable
                    and failure.kind not in NEVER_RETRY
                    and attempt < self.max_retries
                )
                if retry:
                    delay = self._delay(attempt, failure)
                    if deadline is not None and self._clock() + delay > deadline - MIN_ATTEMPT_S:
                        raise _deadline_error(attempt + 1, failure) from None
                    self._sleep(delay)
                    continue
                label = f" {failure.http_status}" if failure.http_status else ""
                # ``from None``: the SDK exception, which may quote upstream text or a key,
                # is not chained into tracebacks; its redacted text is in failure.detail.
                raise LLMError(
                    f"Gemini API error{label}: {failure.message}",
                    retryable=failure.retryable and failure.kind not in NEVER_RETRY,
                    failure=failure,
                ) from None
            latency = time.perf_counter() - start
            finish = None
            candidates = getattr(resp, "candidates", None) or []
            if candidates:
                reason = getattr(candidates[0], "finish_reason", None)
                finish = getattr(reason, "name", None) or (str(reason) if reason else None)
            try:
                text = resp.text
            except Exception as e:  # e.g. blocked response with no text part
                raise LLMError(f"Gemini returned no text ({finish}): {_short(e)}") from None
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


def _deadline_error(attempts_sent: int, last: ApiFailure | None = None) -> LLMError:
    failure = ApiFailure(
        kind="timeout",
        message=(
            f"The time allowed for Gemini on this report ({GENERATION_DEADLINE_S:.0f} s) ran "
            f"out after {attempts_sent} request(s); no further request was sent."
        ),
        retryable=False,
        detail_source="exception",
        detail=last.detail if last else None,
    )
    return LLMError(f"Gemini API error: {failure.message}", failure=failure)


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
        before_attempt: Callable[[], None] | None = None,
        deadline: float | None = None,
    ) -> LLMResponse:
        if before_attempt is not None:
            before_attempt()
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
