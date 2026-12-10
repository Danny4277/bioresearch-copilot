"""Classify Gemini API failures from the google.rpc error envelope.

``models.generate_content`` is served by ``generativelanguage.googleapis.com``, which
returns the google.rpc shape — a numeric ``code``, a ``status`` string and a ``details``
array of typed members::

    {"error": {"code": 429, "message": "...", "status": "RESOURCE_EXHAUSTED",
               "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", ...},
                           {"@type": "type.googleapis.com/google.rpc.RetryInfo",
                            "retryDelay": "39s"},
                           {"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                            "reason": "RATE_LIMIT_EXCEEDED", "metadata": {...}}]}}

This is **not** the snake_case ``rate_limit_exceeded`` / ``quota_exceeded`` schema
documented for the Interactions API; see ``docs/hosting-plan-v0.1.1.md`` §4.1. The SDK
does not parse any of it (``google-genai`` 3.7.0 has no reference to ``RetryInfo``,
``QuotaFailure`` or ``RESOURCE_EXHAUSTED``); it exposes the raw body on
``APIError.details`` with ``.code``, ``.status`` and ``.message``.

Two rules this module exists to enforce:

- A midnight-Pacific reset is only ever offered when daily exhaustion is **established**
  from the error itself (``ApiFailure.kind == "daily_quota"``). Nothing else gets one.
- A retry delay is never invented. ``retry_after`` is set only when the upstream error
  stated one, so an unclassified 429 carries ``None`` and the caller must not guess.

Every message this module produces is **allowlisted**: it is assembled only from the fixed
strings below, an HTTP status and an ``ErrorInfo.reason`` drawn from a known set. No text
from the upstream body reaches ``ApiFailure.message``, because that message is written into
the report, the provenance block and both exports. The upstream message survives only in
``ApiFailure.detail`` — credential-shaped substrings masked, bounded, excluded from
``repr`` — for a developer to print deliberately on a local machine.

Daily exhaustion is classified conservatively. Structured detail decides first: a
``QuotaFailure`` violation naming a per-day quota establishes it, and violations that name
only other quotas rule it out whatever the message says. ``ErrorInfo`` quota metadata is
read the same way. The message alone establishes it only when it names a per-day request
or token quota and mentions no other window; "you exceeded your current quota", "check
quota" or "daily" on its own stay ``quota_unknown``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

ErrorKind = Literal[
    "daily_quota",  # established daily exhaustion; resets at midnight Pacific
    "rate_limit",  # per-minute/second limit; temporary
    "quota_unknown",  # 429 we could not pin down; no time is claimed
    "auth",  # missing, invalid or expired credentials
    "permission",  # key valid, access denied, project restricted or unverified
    "billing",  # payment required, depleted credits, billing not configured
    "server",  # 5xx
    "timeout",  # 408 or a client-side timeout
    "network",  # transport failed before a response
    "other",
]

#: Kinds that must never be retried, whatever the caller's policy.
NEVER_RETRY: frozenset[str] = frozenset({"daily_quota", "auth", "permission", "billing"})

RETRY_INFO = "google.rpc.RetryInfo"
QUOTA_FAILURE = "google.rpc.QuotaFailure"
ERROR_INFO = "google.rpc.ErrorInfo"

PACIFIC = "America/Los_Angeles"

# "PerDay", "per_day", "per-day", "per day" — not "per daylight". The trailing lookahead is
# case-sensitive on purpose so that "PerDayPerProject" matches.
_PER_DAY = re.compile(r"(?i:per[\s_-]?day)(?![a-z])")
_OTHER_WINDOW = re.compile(r"(?i:per[\s_-]?(?:minute|min|second|sec|hour))(?![a-z])")
# A message names a per-day quota only like this: "requests per day", "tokens_per_day",
# "GenerateRequestsPerDay…". Anything vaguer is not evidence of a daily quota.
_MESSAGE_PER_DAY = re.compile(
    r"(?i:requests?|tokens?|calls?|generations?)[\s_-]*(?i:per[\s_-]?day)(?![a-z])"
)
_REASON_SHAPE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
_QUOTA_ID_SHAPE = re.compile(r"^[A-Za-z0-9_.:/\-]{1,160}$")
_DURATION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*s(?:ec(?:onds?)?)?\s*$", re.IGNORECASE)

# Credential-shaped strings are masked before any message leaves this module.
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z_\-]{10,}"),
    re.compile(r"\bhf_[A-Za-z0-9]{10,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"\bya29\.[A-Za-z0-9_\-]{10,}"),
    re.compile(r"(?i)(bearer)\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"(?i)([?&](?:key|api_?key|access_token)=)[^&\s\"']+"),
    re.compile(r"(?i)((?:x-goog-api-)?key[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9._\-]{8,}"),
    re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),
)

MAX_MESSAGE = 200

_HEADLINES: dict[str, str] = {
    "daily_quota": "The daily Gemini quota for this project is used up.",
    "rate_limit": "Gemini is temporarily rate limiting this project.",
    "quota_unknown": "Gemini returned a quota error whose cause could not be identified.",
    "auth": "The Gemini API key was rejected. Check that it is valid and active.",
    "permission": "Gemini denied access for this project or key.",
    "billing": "Gemini reports a billing problem for this project.",
    "server": "Gemini had a temporary server error.",
    "timeout": "The Gemini request timed out.",
    "network": "The Gemini request could not be sent.",
    "other": "The Gemini request failed.",
}

#: Messages for ``kind == "other"`` by HTTP status. Fixed text only.
_OTHER_BY_STATUS: dict[int, str] = {
    400: "Gemini rejected the request as invalid.",
    404: "The requested Gemini model was not found. Check BIOCOPILOT_LLM_MODEL.",
    413: "The request was too large for Gemini.",
}

#: ``ErrorInfo.reason`` values that may appear in a message. Others are kept on the
#: failure only if they are enum-shaped, and never shown.
KNOWN_REASONS: frozenset[str] = frozenset(
    {
        "ACCESS_DENIED",
        "API_KEY_EXPIRED",
        "API_KEY_INVALID",
        "API_KEY_SERVICE_BLOCKED",
        "BILLING_DISABLED",
        "CONSUMER_INVALID",
        "CREDENTIALS_MISSING",
        "PAYMENT_REQUIRED",
        "RATE_LIMIT_EXCEEDED",
        "RESOURCE_EXHAUSTED",
        "SERVICE_DISABLED",
    }
)

_BILLING_REASONS = {"BILLING_DISABLED", "PAYMENT_REQUIRED", "CREDITS_DEPLETED"}
_AUTH_REASONS = {"API_KEY_INVALID", "API_KEY_MISSING", "API_KEY_EXPIRED", "CREDENTIALS_MISSING"}


def redact(text: Any, limit: int = MAX_MESSAGE) -> str:
    """Mask credential-shaped substrings, collapse whitespace and truncate."""
    out = " ".join(str(text).split())
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub(
            lambda m: (m.group(1) + "[redacted]") if m.lastindex else "[redacted]", out
        )
    if len(out) > limit:
        out = out[:limit].rstrip() + "…"
    return out


def parse_duration(value: Any) -> float | None:
    """Parse a protobuf duration as seconds. ``"39s"``, ``39``, ``{"seconds": 39}``."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value >= 0 else None
    if isinstance(value, dict):
        seconds = value.get("seconds")
        nanos = value.get("nanos", 0)
        try:
            total = float(seconds or 0) + float(nanos or 0) / 1e9
        except (TypeError, ValueError):
            return None
        return total if total >= 0 else None
    if isinstance(value, str):
        match = _DURATION.match(value)
        if match:
            return float(match.group(1))
    return None


def next_pacific_midnight(now: datetime | None = None) -> datetime | None:
    """The next 00:00 in ``America/Los_Angeles``, as an aware datetime.

    Returns ``None`` when the zone is unavailable (no system tz database and no
    ``tzdata``): a wrong reset time is worse than none, so nothing is guessed.
    """
    try:
        from zoneinfo import ZoneInfo

        zone = ZoneInfo(PACIFIC)
    except Exception:
        return None
    local = (now or datetime.now(tz=zone)).astimezone(zone)
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    # Re-attach the zone so the result carries the offset in force after any DST change.
    return midnight.replace(tzinfo=zone)


@dataclass(frozen=True)
class ApiFailure:
    """What a failed Gemini call was, in terms the app can act on."""

    kind: ErrorKind
    #: Allowlisted, user-facing. Never contains upstream text.
    message: str
    http_status: int | None = None
    retryable: bool = False
    #: Seconds the upstream error asked us to wait. ``None`` means it said nothing.
    retry_after: float | None = None
    #: Only ever set for ``daily_quota``.
    resets_at: datetime | None = None
    #: ``ErrorInfo.reason``, kept only when enum-shaped.
    reason: str | None = None
    quota_id: str | None = None
    #: Which part of the envelope decided ``kind``, for tests and for the UI's honesty.
    detail_source: str = "exception"
    #: The upstream message, redacted and bounded. For deliberate local diagnostics only:
    #: never rendered by the app, never written to a report, provenance block or export.
    detail: str | None = field(default=None, repr=False, compare=False)

    @property
    def is_quota(self) -> bool:
        return self.kind in ("daily_quota", "rate_limit", "quota_unknown")

    @property
    def shows_reset_time(self) -> bool:
        """Only established daily exhaustion may show a scheduled reset."""
        return self.kind == "daily_quota" and self.resets_at is not None


def _error_body(exc: BaseException) -> dict[str, Any]:
    details = getattr(exc, "details", None)
    if isinstance(details, list) and len(details) == 1:
        details = details[0]
    if not isinstance(details, dict):
        return {}
    inner = details.get("error")
    return inner if isinstance(inner, dict) else details


def _members(body: dict[str, Any], suffix: str) -> list[dict[str, Any]]:
    items = body.get("details")
    if not isinstance(items, list):
        return []
    return [
        item
        for item in items
        if isinstance(item, dict) and str(item.get("@type", "")).endswith(suffix)
    ]


def _status_code(exc: BaseException, body: dict[str, Any]) -> int | None:
    for value in (
        getattr(exc, "code", None),
        getattr(exc, "status_code", None),
        body.get("code"),
    ):
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.isdigit():
            return int(value)
    return None


_TIMEOUT_NAMES = ("ReadTimeout", "WriteTimeout", "PoolTimeout", "TimeoutException")


def _is_client_timeout(exc: BaseException) -> bool:
    """The request ran out of time on our side (our per-request timeout), as opposed to a
    408/504 answer from the server."""
    chain = [e for e in (exc, exc.__cause__, exc.__context__) if e is not None]
    return any(
        isinstance(e, TimeoutError)
        or type(e).__name__.endswith(
            ("ReadTimeout", "WriteTimeout", "PoolTimeout", "TimeoutException")
        )
        for e in chain
    )


def _is_network_error(exc: BaseException) -> bool:
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    names = {type(e).__name__ for e in (exc, exc.__cause__, exc.__context__) if e is not None}
    return any(
        name.endswith(("ConnectError", "ConnectTimeout", "ReadTimeout", "ReadError"))
        or name in {"gaierror", "RemoteProtocolError", "ProtocolError", "SSLError"}
        for name in names
    )


def _reason(body: dict[str, Any]) -> str | None:
    for info in _members(body, ERROR_INFO):
        value = info.get("reason")
        if isinstance(value, str) and _REASON_SHAPE.match(value):
            return value
    return None


def _clean_quota_id(value: str) -> str | None:
    return value if _QUOTA_ID_SHAPE.match(value) else None


def _quota_strings(violation: dict[str, Any]) -> list[str]:
    return [
        v
        for k in ("quotaId", "quota_id", "quotaMetric", "quota_metric")
        if isinstance(v := violation.get(k), str) and v
    ]


def _daily_from_quota_failure(violations: list[Any]) -> tuple[bool | None, str | None]:
    """``True``/``False`` when the violations decide it, ``None`` when there are none.

    Any violation naming a per-day quota establishes daily exhaustion (the day's quota is
    gone even if a per-minute one is too). Violations that name only other quotas rule it
    out. Violations that name no quota at all decide nothing.
    """
    named = [(v, _quota_strings(v)) for v in violations if isinstance(v, dict)]
    named = [(v, strings) for v, strings in named if strings]
    for _, strings in named:
        for value in strings:
            if _PER_DAY.search(value):
                return True, _clean_quota_id(strings[0])
    if named:
        return False, _clean_quota_id(named[0][1][0])
    return None, None


def _daily_from_error_info(body: dict[str, Any]) -> bool | None:
    """Read only quota-named metadata; a per-day value with no other window decides it."""
    values: list[str] = []
    for info in _members(body, ERROR_INFO):
        metadata = info.get("metadata")
        if isinstance(metadata, dict):
            values += [
                v for k, v in metadata.items() if "quota" in str(k).lower() and isinstance(v, str)
            ]
    if not values:
        return None
    if any(_OTHER_WINDOW.search(v) for v in values):
        return False
    return True if any(_PER_DAY.search(v) for v in values) else None


def _daily_from_message(message: str) -> bool:
    return bool(_MESSAGE_PER_DAY.search(message)) and not _OTHER_WINDOW.search(message)


def _compose(kind: ErrorKind, reason: str | None, status: int | None = None) -> str:
    text = _HEADLINES[kind]
    if kind == "other" and status in _OTHER_BY_STATUS:
        text = _OTHER_BY_STATUS[status]
    if reason in KNOWN_REASONS:
        text = f"{text} ({reason})"
    return text


def _classify_quota(
    body: dict[str, Any], status: int | None, now: datetime | None, detail: str
) -> ApiFailure:
    reason = _reason(body)
    retry_after = None
    for member in _members(body, RETRY_INFO):
        retry_after = parse_duration(member.get("retryDelay", member.get("retry_delay")))
        if retry_after is not None:
            break

    violations: list[Any] = []
    for member in _members(body, QUOTA_FAILURE):
        found = member.get("violations")
        if isinstance(found, list):
            violations.extend(found)

    by_quota, quota_id = _daily_from_quota_failure(violations)
    by_info = None
    if by_quota is not None:
        daily, source = by_quota, "quota_failure"
    else:
        by_info = _daily_from_error_info(body)
        if by_info is not None:
            daily, source = by_info, "error_info"
        else:
            daily, source = _daily_from_message(str(body.get("message") or "")), "message"
    # Structured evidence of a shorter window: a named non-daily quota.
    other_window = by_quota is False or by_info is False

    if daily:
        return ApiFailure(
            kind="daily_quota",
            message=_compose("daily_quota", reason),
            http_status=status,
            retryable=False,
            retry_after=None,
            resets_at=next_pacific_midnight(now),
            reason=reason,
            quota_id=quota_id,
            detail_source=source,
            detail=detail,
        )

    # A temporary limit needs evidence: the server stated a delay, or the violated quota is
    # named and is not a daily one. A reason code alone (RATE_LIMIT_EXCEEDED is also sent
    # with daily exhaustion) does not distinguish them, so it stays quota_unknown.
    if retry_after is not None or other_window:
        if retry_after is not None:
            source = "retry_info"
        elif by_quota is False:
            source = "quota_failure"
        else:
            source = "error_info"
        return ApiFailure(
            kind="rate_limit",
            message=_compose("rate_limit", reason),
            http_status=status,
            retryable=True,
            retry_after=retry_after,
            reason=reason,
            quota_id=quota_id,
            detail_source=source,
            detail=detail,
        )

    return ApiFailure(
        kind="quota_unknown",
        message=_compose("quota_unknown", reason),
        http_status=status,
        retryable=True,
        retry_after=None,  # never invented
        reason=reason,
        detail_source="http_status",
        detail=detail,
    )


def classify(exc: BaseException, *, now: datetime | None = None) -> ApiFailure:
    """Turn an SDK exception into an :class:`ApiFailure`. Never raises."""
    try:
        body = _error_body(exc)
        status = _status_code(exc, body)
        raw_message = body.get("message") or str(exc)
        detail = redact(raw_message)
        rpc_status = body.get("status") if isinstance(body.get("status"), str) else None
        reason = _reason(body)

        if status is None and _is_client_timeout(exc):
            # Not retried: the request may already have been counted by Gemini, and a
            # second one would most likely take as long again.
            return ApiFailure(
                kind="timeout",
                message=_compose("timeout", None),
                retryable=False,
                detail_source="exception",
                detail=detail,
            )

        if status is None and _is_network_error(exc):
            return ApiFailure(
                kind="network",
                message=_compose("network", None),
                retryable=True,
                detail_source="exception",
                detail=detail,
            )

        if status == 429 or rpc_status == "RESOURCE_EXHAUSTED":
            return _classify_quota(body, status or 429, now, detail)

        kind: ErrorKind
        if status == 402 or reason in _BILLING_REASONS:
            kind = "billing"
        elif status == 401 or reason in _AUTH_REASONS:
            kind = "auth"
        elif status == 403 or rpc_status == "PERMISSION_DENIED":
            kind = "permission"
        elif status == 408 or rpc_status == "DEADLINE_EXCEEDED" or status == 504:
            kind = "timeout"
        elif status is not None and 500 <= status < 600:
            kind = "server"
        elif _is_network_error(exc):
            kind = "network"
        else:
            kind = "other"

        return ApiFailure(
            kind=kind,
            message=_compose(kind, reason, status),
            http_status=status,
            retryable=kind in {"server", "timeout", "network"},
            reason=reason,
            detail_source="error_info" if reason else ("status" if rpc_status else "http_status"),
            detail=detail,
        )
    except Exception:  # classification must never be the thing that fails a request
        return ApiFailure(kind="other", message=_HEADLINES["other"], detail_source="exception")
