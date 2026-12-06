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

Every string this module produces is redacted and bounded, because failure messages reach
the report, the provenance block and both exports.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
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

_PER_DAY = re.compile(r"per[\s_-]?day", re.IGNORECASE)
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
)

MAX_MESSAGE = 200

_HEADLINES: dict[str, str] = {
    "daily_quota": "The daily Gemini quota for this project is used up.",
    "rate_limit": "Gemini is rate limiting this project.",
    "quota_unknown": "Gemini returned a quota error that could not be identified.",
    "auth": "The Gemini credentials were rejected.",
    "permission": "Gemini denied access for this project or key.",
    "billing": "Gemini reports a billing problem for this project.",
    "server": "Gemini had a server error.",
    "timeout": "The Gemini request timed out.",
    "network": "The Gemini request could not be sent.",
    "other": "The Gemini request failed.",
}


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
    message: str
    http_status: int | None = None
    retryable: bool = False
    #: Seconds the upstream error asked us to wait. ``None`` means it said nothing.
    retry_after: float | None = None
    #: Only ever set for ``daily_quota``.
    resets_at: datetime | None = None
    reason: str | None = None
    quota_id: str | None = None
    #: Which part of the envelope decided ``kind``, for tests and for the UI's honesty.
    detail_source: str = "exception"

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


def _is_network_error(exc: BaseException) -> bool:
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    names = {type(e).__name__ for e in (exc, exc.__cause__, exc.__context__) if e is not None}
    return any(
        name.endswith(("ConnectError", "ConnectTimeout", "ReadTimeout", "ReadError"))
        or name in {"gaierror", "RemoteProtocolError", "ProtocolError", "SSLError"}
        for name in names
    )


def _quota_failure_is_daily(violations: list[dict[str, Any]]) -> tuple[bool, str | None]:
    for violation in violations:
        if not isinstance(violation, dict):
            continue
        for field in ("quotaId", "quota_id", "quotaMetric", "quota_metric", "subject"):
            value = violation.get(field)
            if isinstance(value, str) and _PER_DAY.search(value):
                return True, redact(value, 80)
    # A QuotaFailure with no per-day marker: a quota problem, but not an established daily one.
    for violation in violations:
        if isinstance(violation, dict):
            for field in ("quotaId", "quota_id", "quotaMetric", "quota_metric"):
                value = violation.get(field)
                if isinstance(value, str) and value:
                    return False, redact(value, 80)
    return False, None


def _error_info_is_daily(infos: list[dict[str, Any]]) -> bool:
    for info in infos:
        metadata = info.get("metadata")
        if isinstance(metadata, dict):
            for value in metadata.values():
                if isinstance(value, str) and _PER_DAY.search(value):
                    return True
        reason = info.get("reason")
        if isinstance(reason, str) and _PER_DAY.search(reason.replace("_", " ")):
            return True
    return False


def _classify_quota(
    exc: BaseException, body: dict[str, Any], status: int | None, now: datetime | None
) -> ApiFailure:
    message = body.get("message") or str(exc)
    infos = _members(body, ERROR_INFO)
    reason = next(
        (i.get("reason") for i in infos if isinstance(i.get("reason"), str)),
        None,
    )
    retry_after = None
    for member in _members(body, RETRY_INFO):
        retry_after = parse_duration(member.get("retryDelay", member.get("retry_delay")))
        if retry_after is not None:
            break

    violations: list[dict[str, Any]] = []
    for member in _members(body, QUOTA_FAILURE):
        found = member.get("violations")
        if isinstance(found, list):
            violations.extend(found)
    daily_by_quota, quota_id = _quota_failure_is_daily(violations)
    daily_by_info = _error_info_is_daily(infos)
    daily_by_message = bool(_PER_DAY.search(str(message)))

    if daily_by_quota or daily_by_info or daily_by_message:
        if daily_by_quota:
            source = "quota_failure"
        elif daily_by_info:
            source = "error_info"
        else:
            source = "message"
        return ApiFailure(
            kind="daily_quota",
            message=f"{_HEADLINES['daily_quota']} {redact(message)}".strip(),
            http_status=status,
            retryable=False,
            retry_after=None,
            resets_at=next_pacific_midnight(now),
            reason=redact(reason, 60) if reason else None,
            quota_id=quota_id,
            detail_source=source,
        )

    if retry_after is not None or violations or reason:
        return ApiFailure(
            kind="rate_limit",
            message=f"{_HEADLINES['rate_limit']} {redact(message)}".strip(),
            http_status=status,
            retryable=True,
            retry_after=retry_after,
            reason=redact(reason, 60) if reason else None,
            quota_id=quota_id,
            detail_source="retry_info" if retry_after is not None else "quota_failure",
        )

    return ApiFailure(
        kind="quota_unknown",
        message=f"{_HEADLINES['quota_unknown']} {redact(message)}".strip(),
        http_status=status,
        retryable=True,
        retry_after=None,  # never invented
        detail_source="http_status",
    )


def classify(exc: BaseException, *, now: datetime | None = None) -> ApiFailure:
    """Turn an SDK exception into an :class:`ApiFailure`. Never raises."""
    try:
        body = _error_body(exc)
        status = _status_code(exc, body)
        message = body.get("message") or str(exc)
        rpc_status = body.get("status") if isinstance(body.get("status"), str) else None
        reason = next(
            (
                info.get("reason")
                for info in _members(body, ERROR_INFO)
                if isinstance(info.get("reason"), str)
            ),
            None,
        )

        if status is None and _is_network_error(exc):
            return ApiFailure(
                kind="network",
                message=f"{_HEADLINES['network']} {redact(message)}".strip(),
                retryable=True,
                detail_source="exception",
            )

        if status == 429 or rpc_status == "RESOURCE_EXHAUSTED":
            return _classify_quota(exc, body, status or 429, now)

        kind: ErrorKind
        if status == 402 or (reason or "").upper() in {
            "BILLING_DISABLED",
            "PAYMENT_REQUIRED",
            "CREDITS_DEPLETED",
        }:
            kind = "billing"
        elif status == 401 or (reason or "").upper() in {
            "API_KEY_INVALID",
            "API_KEY_MISSING",
            "API_KEY_EXPIRED",
            "CREDENTIALS_MISSING",
        }:
            kind = "auth"
        elif status == 403 or rpc_status == "PERMISSION_DENIED":
            kind = "permission"
        elif status == 408 or rpc_status == "DEADLINE_EXCEEDED" or status == 504:
            kind = "timeout"
        elif status is not None and 500 <= status < 600:
            kind = "server"
        elif status == 400 and re.search(r"(?i)\bbilling\b", str(message)):
            kind = "billing"
        elif _is_network_error(exc):
            kind = "network"
        else:
            kind = "other"

        return ApiFailure(
            kind=kind,
            message=f"{_HEADLINES[kind]} {redact(message)}".strip(),
            http_status=status,
            retryable=kind in {"server", "timeout", "network"},
            reason=redact(reason, 60) if reason else None,
            detail_source="error_info" if reason else ("status" if rpc_status else "http_status"),
        )
    except Exception:  # classification must never be the thing that fails a request
        return ApiFailure(
            kind="other",
            message=_HEADLINES["other"],
            retryable=False,
            detail_source="exception",
        )
