"""Classification of Gemini `generateContent` failures. Entirely offline.

Fixtures come from `tests/fixtures/gemini_errors/`; `real/` was captured from the live
endpoint without a working credential, `synthetic/` is hand-written from the documented
google.rpc structures. Its README says which is which, and every test below names the
directory it reads so the distinction survives in the test output.
"""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from src.models.api_errors import (
    NEVER_RETRY,
    ApiFailure,
    classify,
    next_pacific_midnight,
    parse_duration,
    redact,
)

FIXTURES = Path(__file__).parent / "fixtures" / "gemini_errors"
PACIFIC = ZoneInfo("America/Los_Angeles")


class APIError(Exception):
    """Stands in for ``google.genai.errors.APIError``: code, status, message, raw details."""

    def __init__(self, code, body):
        error = body.get("error", body)
        super().__init__(error.get("message", "error"))
        self.code = code
        self.status = error.get("status")
        self.message = error.get("message")
        self.details = body


def load(kind: str, name: str) -> dict:
    return json.loads((FIXTURES / kind / name).read_text())


def from_fixture(kind: str, name: str) -> ApiFailure:
    body = load(kind, name)
    return classify(APIError(body["error"]["code"], body))


# --------------------------------------------------------------------------- real fixtures


def test_real_403_without_a_key_is_a_permission_error():
    failure = from_fixture("real", "403-permission-denied-no-key.json")
    assert failure.kind == "permission"
    assert failure.http_status == 403
    assert failure.reason == "ACCESS_DENIED"
    assert not failure.retryable
    assert failure.kind in NEVER_RETRY
    assert failure.resets_at is None and not failure.shows_reset_time


def test_real_400_invalid_key_is_an_auth_error_despite_the_400():
    # The endpoint returns 400 INVALID_ARGUMENT, not 401: the reason is what decides.
    failure = from_fixture("real", "400-api-key-invalid.json")
    assert failure.kind == "auth"
    assert failure.http_status == 400
    assert failure.reason == "API_KEY_INVALID"
    assert not failure.retryable and failure.kind in NEVER_RETRY
    assert failure.detail_source == "error_info"


# ---------------------------------------------------------------------- synthetic fixtures


def test_quota_failure_per_day_establishes_daily_exhaustion():
    failure = from_fixture("synthetic", "429-daily-quota-failure.json")
    assert failure.kind == "daily_quota"
    assert failure.detail_source == "quota_failure"
    assert "PerDay" in (failure.quota_id or "")
    assert not failure.retryable and failure.kind in NEVER_RETRY
    assert failure.retry_after is None  # a daily quota gets no retry delay
    assert failure.shows_reset_time
    assert failure.resets_at.tzinfo is not None


def test_per_minute_quota_with_retry_info_is_a_temporary_rate_limit():
    failure = from_fixture("synthetic", "429-per-minute-with-retry-info.json")
    assert failure.kind == "rate_limit"
    assert failure.retryable and failure.kind not in NEVER_RETRY
    assert failure.retry_after == 39.0
    assert failure.detail_source == "retry_info"
    assert failure.resets_at is None and not failure.shows_reset_time


def test_bare_429_is_unknown_and_invents_no_retry_time():
    failure = from_fixture("synthetic", "429-bare.json")
    assert failure.kind == "quota_unknown"
    assert failure.retry_after is None
    assert failure.resets_at is None and not failure.shows_reset_time
    assert failure.retryable  # a single bounded retry is allowed; a reset claim is not


def test_malformed_details_do_not_crash_and_claim_nothing():
    failure = from_fixture("synthetic", "429-malformed-details.json")
    assert failure.kind == "quota_unknown"
    assert failure.retry_after is None  # "soon" is not a duration
    assert failure.resets_at is None


def test_server_error_is_retryable_and_billing_error_is_not():
    server = from_fixture("synthetic", "503-unavailable.json")
    assert server.kind == "server" and server.retryable
    billing = from_fixture("synthetic", "402-billing.json")
    assert billing.kind == "billing" and not billing.retryable
    assert billing.kind in NEVER_RETRY


def test_credentials_in_an_error_message_are_redacted():
    body = load("synthetic", "429-leaky-message.json")
    raw = body["error"]["message"]
    assert "AIzaSy" in raw and "ya29." in raw  # the fixture really does carry them
    failure = classify(APIError(429, body))
    assert "AIzaSy" not in failure.message
    assert "ya29." not in failure.message
    assert "[redacted]" in failure.message


# ------------------------------------------------------------------- missing / odd shapes


def test_exception_with_no_details_at_all_still_classifies():
    class Bare(Exception):
        code = 500

    failure = classify(Bare("upstream fell over"))
    assert failure.kind == "server" and failure.retryable
    assert failure.http_status == 500


def test_unexpected_details_type_is_ignored():
    class Odd(Exception):
        code = 429
        details = "a string, not a body"

    failure = classify(Odd("boom"))
    assert failure.kind == "quota_unknown" and failure.retry_after is None


def test_details_wrapped_in_a_single_element_list():
    body = load("synthetic", "429-daily-quota-failure.json")

    class Wrapped(Exception):
        code = 429
        details = [body]

    assert classify(Wrapped("boom")).kind == "daily_quota"


def test_resource_exhausted_without_a_numeric_code():
    class NoCode(Exception):
        details = {"error": {"status": "RESOURCE_EXHAUSTED", "message": "quota"}}

    failure = classify(NoCode("quota"))
    assert failure.kind == "quota_unknown"
    assert failure.http_status == 429


def test_network_errors_are_retryable_and_carry_no_status():
    failure = classify(ConnectionError("connection reset"))
    assert failure.kind == "network" and failure.retryable
    assert failure.http_status is None


def test_classify_never_raises_on_a_hostile_exception():
    class Hostile(Exception):
        @property
        def details(self):
            raise RuntimeError("no")

        @property
        def code(self):
            raise RuntimeError("no")

    failure = classify(Hostile("boom"))
    assert failure.kind == "other" and not failure.retryable


def test_per_day_in_the_message_alone_establishes_daily_exhaustion():
    body = {
        "error": {
            "code": 429,
            "status": "RESOURCE_EXHAUSTED",
            "message": "Quota exceeded for metric generate_requests_per_day.",
        }
    }
    failure = classify(APIError(429, body))
    assert failure.kind == "daily_quota" and failure.detail_source == "message"


# ---------------------------------------------------------------------------- helpers


@pytest.mark.parametrize(
    "value,expected",
    [
        ("39s", 39.0),
        ("0.5s", 0.5),
        ("39", None),
        ("soon", None),
        (39, 39.0),
        (-1, None),
        (True, None),
        ({"seconds": 39}, 39.0),
        ({"seconds": 39, "nanos": 500_000_000}, 39.5),
        ({"seconds": "x"}, None),
        (None, None),
        ([], None),
    ],
)
def test_parse_duration(value, expected):
    assert parse_duration(value) == expected


@pytest.mark.parametrize(
    "text",
    [
        "key AIzaSyAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA failed",
        "token hf_aaaaaaaaaaaaaaaaaaaaaaaa rejected",
        "authorization: Bearer abcdefgh12345678",
        "GET /v1beta/models?key=secretvaluehere",
        'x-goog-api-key: "AIzaSyBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"',
    ],
)
def test_redact_masks_credential_shapes(text):
    out = redact(text)
    assert "[redacted]" in out
    for leak in ("AIzaSy", "hf_aaaa", "abcdefgh12345678", "secretvaluehere"):
        assert leak not in out


def test_redact_collapses_whitespace_and_bounds_length():
    out = redact("a\n\n  b" + "x" * 500, limit=20)
    assert "\n" not in out and len(out) <= 21 and out.endswith("…")


def test_next_pacific_midnight_is_the_following_local_midnight():
    now = datetime(2026, 7, 4, 13, 30, tzinfo=PACIFIC)
    reset = next_pacific_midnight(now)
    assert (reset.year, reset.month, reset.day) == (2026, 7, 5)
    assert (reset.hour, reset.minute) == (0, 0)
    assert reset.utcoffset().total_seconds() == -7 * 3600  # PDT


def test_next_pacific_midnight_across_the_dst_boundary():
    # 2026-11-01 is the US fall-back; the reset that follows is in PST, not PDT.
    now = datetime(2026, 11, 1, 10, 0, tzinfo=PACIFIC)
    reset = next_pacific_midnight(now)
    assert (reset.month, reset.day, reset.hour) == (11, 2, 0)
    assert reset.utcoffset().total_seconds() == -8 * 3600  # PST


def test_next_pacific_midnight_converts_a_utc_instant():
    now = datetime(2026, 7, 4, 2, 0, tzinfo=ZoneInfo("UTC"))  # 2026-07-03 19:00 PDT
    reset = next_pacific_midnight(now)
    assert (reset.month, reset.day) == (7, 4)


def test_only_daily_quota_may_show_a_reset_time():
    for kind in ("rate_limit", "quota_unknown", "auth", "permission", "server", "network"):
        assert not ApiFailure(kind=kind, message="m").shows_reset_time
    assert not ApiFailure(kind="daily_quota", message="m").shows_reset_time
    assert ApiFailure(
        kind="daily_quota", message="m", resets_at=datetime.now(tz=PACIFIC)
    ).shows_reset_time


def test_never_retry_set_is_exactly_the_four_kinds():
    assert NEVER_RETRY == {"daily_quota", "auth", "permission", "billing"}
