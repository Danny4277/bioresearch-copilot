"""Outbound HTTP counts, measured — not inferred from the retry policy.

These tests drive the real ``google-genai`` client through an ``httpx2.MockTransport``, so
every assertion below is a count of requests that actually left the client. Nothing here
touches the network: the transport answers from the fixtures in
``tests/fixtures/gemini_errors/`` and the key is a fake string.

CI installs the ``[llm]`` extra and sets ``BIOCOPILOT_REQUIRE_LLM_TESTS=1``, so there a
missing SDK is a failure, not a silent skip. On a local clone without the extra they are
skipped. Two guards make the offline claim checkable rather than asserted: every socket
connection is refused for the duration of each test, and the Gemini key variables are
removed from the environment, so a test that tried to reach Google, or needed a real key,
would fail.
"""

import json
import os
import socket
from pathlib import Path

import pytest

if os.environ.get("BIOCOPILOT_REQUIRE_LLM_TESTS") == "1":
    import httpx2
    from google import genai
else:
    genai = pytest.importorskip("google.genai", reason='requires pip install -e ".[llm]"')
    httpx2 = pytest.importorskip("httpx2", reason="the google-genai HTTP client")

from google.genai.types import HttpOptions  # noqa: E402

from src.models.llm import GeminiProvider, LLMError, _client_kwargs  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "gemini_errors"
FAKE_KEY = "AIzaNOTAREALKEY0000000000000000000000000"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No real network and no real key: either would make a test fail, not pass quietly."""

    def refuse(*args, **kwargs):
        raise AssertionError(f"a test tried to open a real network connection: {args!r}")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_the_offline_guard_is_active():
    with pytest.raises(AssertionError, match="real network"):
        socket.create_connection(("generativelanguage.googleapis.com", 443))


def body(kind: str, name: str) -> dict:
    return json.loads((FIXTURES / kind / name).read_text())


def _retry_options():
    """The retry options the application pins on its own clients."""
    http_options = _client_kwargs().get("http_options")
    return getattr(http_options, "retry_options", None)


def provider(status: int, payload: dict, **kw):
    """A provider whose SDK client answers every request with ``payload``.

    The client carries the same retry options the application pins in production, so the
    counts below measure our policy and the SDK's together.
    """
    calls: list[str] = []

    def handler(request):
        calls.append(str(request.url))
        return httpx2.Response(status, json=payload)

    client = genai.Client(
        api_key=FAKE_KEY,
        http_options=HttpOptions(
            client_args={"transport": httpx2.MockTransport(handler)},
            retry_options=_retry_options(),
        ),
    )
    return (
        GeminiProvider("gemini-3.8-flash", client=client, sleep=lambda s: None, **kw),
        calls,
    )


def generate(p):
    return p.generate_json(system="s", prompt="p", schema={"type": "object"})


# ------------------------------------------------------------------ the SDK's own retries


def test_the_sdk_is_pinned_to_a_single_attempt():
    options = _retry_options()
    assert options is not None and options.attempts == 1


def test_sdk_makes_one_request_per_call_under_our_pinning():
    # Measured, not assumed: the installed SDK (3.7.0) already makes one request by
    # default, so attempts=1 is pinning against a future default, not a fix.
    p, calls = provider(503, body("synthetic", "503-unavailable.json"), max_retries=0)
    with pytest.raises(LLMError):
        generate(p)
    assert len(calls) == 1


# --------------------------------------------------------- never retried, whatever happens


def test_confirmed_daily_exhaustion_is_requested_exactly_once():
    p, calls = provider(429, body("synthetic", "429-daily-quota-failure.json"), max_retries=3)
    with pytest.raises(LLMError) as info:
        generate(p)
    assert len(calls) == 1
    failure = info.value.failure
    assert failure.kind == "daily_quota" and not info.value.retryable
    assert failure.shows_reset_time


def test_invalid_credentials_are_requested_exactly_once():
    p, calls = provider(400, body("real", "400-api-key-invalid.json"), max_retries=3)
    with pytest.raises(LLMError) as info:
        generate(p)
    assert len(calls) == 1
    assert info.value.failure.kind == "auth" and not info.value.retryable


def test_permission_denied_is_requested_exactly_once():
    p, calls = provider(403, body("real", "403-permission-denied-no-key.json"), max_retries=3)
    with pytest.raises(LLMError):
        generate(p)
    assert len(calls) == 1


def test_billing_errors_are_requested_exactly_once():
    p, calls = provider(402, body("synthetic", "402-billing.json"), max_retries=3)
    with pytest.raises(LLMError) as info:
        generate(p)
    assert len(calls) == 1
    assert info.value.failure.kind == "billing"


# ------------------------------------------------------------- one bounded retry policy


def test_transient_failures_are_bounded_by_max_retries():
    p, calls = provider(503, body("synthetic", "503-unavailable.json"), max_retries=2)
    with pytest.raises(LLMError) as info:
        generate(p)
    assert len(calls) == 3  # the first attempt plus two retries, and no SDK retries inside
    assert info.value.retryable


def test_rate_limits_honour_the_servers_retry_delay_bounded():
    waits: list[float] = []
    payload = body("synthetic", "429-per-minute-with-retry-info.json")
    p, calls = provider(429, payload, max_retries=1)
    p._sleep = waits.append
    with pytest.raises(LLMError) as info:
        generate(p)
    assert len(calls) == 2
    assert waits == [30.0]  # RetryInfo said 39 s; max_retry_delay caps it at 30
    assert info.value.failure.retry_after == 39.0


def test_unknown_quota_errors_retry_on_backoff_without_a_claimed_delay():
    waits: list[float] = []
    p, calls = provider(429, body("synthetic", "429-bare.json"), max_retries=1, backoff=2.0)
    p._sleep = waits.append
    with pytest.raises(LLMError) as info:
        generate(p)
    assert len(calls) == 2
    assert waits == [2.0]  # our backoff, because the server named no delay
    failure = info.value.failure
    assert failure.kind == "quota_unknown" and failure.retry_after is None
    assert not failure.shows_reset_time


def test_a_successful_call_makes_exactly_one_request():
    payload = {
        "candidates": [
            {
                "content": {"parts": [{"text": '{"ok": true}'}], "role": "model"},
                "finishReason": "STOP",
            }
        ],
        "modelVersion": "gemini-3.8-flash-001",
        "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3, "totalTokenCount": 10},
    }
    p, calls = provider(200, payload)
    out = generate(p)
    assert out.text == '{"ok": true}'
    assert len(calls) == 1


# ----------------------------------------------------------------------------- leak checks


def test_the_api_key_never_reaches_the_error_message():
    leaky = body("synthetic", "429-leaky-message.json")
    p, _ = provider(429, leaky, max_retries=0)
    with pytest.raises(LLMError) as info:
        generate(p)
    text = str(info.value)
    assert FAKE_KEY not in text and "AIzaSy" not in text and "ya29." not in text
    assert leaky["error"]["message"][:30] not in text  # no upstream text at all
