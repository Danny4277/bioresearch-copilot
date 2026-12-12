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
    return json.loads((FIXTURES / kind / name).read_text(encoding="utf-8"))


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
    # The message is allowlisted: no upstream text at all, redacted or otherwise.
    assert "AIzaSy" not in failure.message and "ya29." not in failure.message
    assert "Quota exceeded for request" not in failure.message
    # The local-only detail keeps the upstream text, with the credentials masked.
    assert "AIzaSy" not in failure.detail and "ya29." not in failure.detail
    assert "[redacted]" in failure.detail
    assert "detail=" not in repr(failure) and "[redacted]" not in repr(failure)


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


# ------------------------------------------------- conservative daily classification


def _429(message="Resource has been exhausted.", details=None):
    error = {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": message}
    if details is not None:
        error["details"] = details
    return classify(APIError(429, {"error": error}))


def _violation(quota_id):
    return {
        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
        "violations": [{"quotaId": quota_id}],
    }


def _info(reason="RATE_LIMIT_EXCEEDED", **metadata):
    return {
        "@type": "type.googleapis.com/google.rpc.ErrorInfo",
        "reason": reason,
        "domain": "googleapis.com",
        "metadata": metadata,
    }


@pytest.mark.parametrize(
    "message",
    [
        "You exceeded your current quota, please check your plan and billing details.",
        "Resource has been exhausted (e.g. check quota).",
        "Daily limit reached.",
        "Quota exceeded. Try again tomorrow.",
        "Too many requests per daylight hour.",
        # names a per-day quota but also another window: ambiguous
        "Exceeded requests per day or requests per minute for this model.",
    ],
)
def test_generic_or_ambiguous_messages_stay_unknown(message):
    failure = _429(message)
    assert failure.kind == "quota_unknown"
    assert failure.resets_at is None and not failure.shows_reset_time
    assert failure.retry_after is None


def test_the_free_tier_billing_wording_in_a_429_is_not_a_billing_error():
    failure = _429("You exceeded your current quota, please check your plan and billing details.")
    assert failure.kind == "quota_unknown"


def test_a_reason_code_alone_does_not_make_a_rate_limit():
    # RATE_LIMIT_EXCEEDED is sent with daily exhaustion too, so it decides nothing.
    failure = _429(details=[_info()])
    assert failure.kind == "quota_unknown"
    assert failure.reason == "RATE_LIMIT_EXCEEDED"
    assert not failure.shows_reset_time


def test_structured_non_daily_quota_overrides_a_per_day_message():
    failure = _429(
        "Quota exceeded for metric generate_requests_per_day.",
        [_violation("GenerateRequestsPerMinutePerProjectPerModel-FreeTier")],
    )
    assert failure.kind == "rate_limit"
    assert failure.detail_source == "quota_failure"
    assert not failure.shows_reset_time


def test_a_daily_violation_wins_over_a_per_minute_one():
    failure = _429(
        details=[
            {
                "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [
                    {"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"},
                    {"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"},
                ],
            }
        ]
    )
    assert failure.kind == "daily_quota" and failure.shows_reset_time


def test_violations_without_quota_names_decide_nothing():
    unnamed = {
        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
        "violations": [{"description": "limit"}],
    }
    assert _429(details=[unnamed]).kind == "quota_unknown"


def test_error_info_quota_metadata_establishes_daily():
    failure = _429(details=[_info(quota_id="GenerateRequestsPerDayPerProjectPerModel")])
    assert failure.kind == "daily_quota" and failure.detail_source == "error_info"


def test_error_info_metadata_outside_quota_keys_is_ignored():
    failure = _429(details=[_info(service="requests per day service")])
    assert failure.kind == "quota_unknown"


def test_error_info_metadata_naming_two_windows_is_a_rate_limit_not_daily():
    failure = _429(details=[_info(quota_id="RequestsPerDay", quota_location="RequestsPerMinute")])
    assert failure.kind == "rate_limit" and not failure.shows_reset_time


def test_retry_info_alone_is_a_rate_limit_with_the_stated_delay():
    failure = _429(
        details=[{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "7s"}]
    )
    assert failure.kind == "rate_limit" and failure.retry_after == 7.0


def test_daily_exhaustion_carries_no_retry_delay_even_when_one_is_sent():
    failure = _429(
        details=[
            _violation("GenerateRequestsPerDayPerProjectPerModel-FreeTier"),
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "43s"},
        ]
    )
    assert failure.kind == "daily_quota" and failure.retry_after is None


# ------------------------------------------------------------- allowlisted messages


def test_messages_are_allowlisted_for_every_fixture():
    from src.models.api_errors import _HEADLINES, _OTHER_BY_STATUS, KNOWN_REASONS

    allowed = set(_HEADLINES.values()) | set(_OTHER_BY_STATUS.values())
    for kind in ("real", "synthetic"):
        for path in (FIXTURES / kind).glob("*.json"):
            failure = from_fixture(kind, path.name)
            base = failure.message.split(" (")[0]
            assert base in allowed, path.name
            suffix = failure.message[len(base) :]
            assert suffix == "" or suffix.strip(" ()") in KNOWN_REASONS, path.name


def test_unknown_or_odd_reasons_are_never_shown():
    failure = _429(details=[_info(reason="SOMETHING_NEW_FROM_GOOGLE")])
    assert "SOMETHING_NEW" not in failure.message
    weird = _429(details=[_info(reason="has spaces <script>")])
    assert weird.reason is None and "<script>" not in weird.message


def test_404_has_a_useful_fixed_message():
    class NotFound(Exception):
        code = 404
        details = {
            "error": {"code": 404, "message": "models/x is not found", "status": "NOT_FOUND"}
        }

    failure = classify(NotFound("models/x is not found"))
    assert failure.kind == "other" and "BIOCOPILOT_LLM_MODEL" in failure.message
    assert "models/x" not in failure.message
