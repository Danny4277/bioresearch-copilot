"""Access modes and what the app says when a live report cannot be generated.

Plain data and pure functions, no Streamlit import, so every message is unit-testable.
The wording follows two rules from ``src.models.api_errors``:

- A scheduled midnight-Pacific reset is shown only when daily exhaustion was established
  from the error itself (``ApiFailure.shows_reset_time``).
- A retry time is shown only when Gemini stated one (``ApiFailure.retry_after``). Nothing
  here estimates, rounds up to "about a minute" or otherwise invents one.

Messages are built from fixed text and parsed numbers only; ``ApiFailure.detail`` (the
upstream text) is never read here.

Personal API keys (Step 3) live only in this session's ``st.session_state``, wrapped in
:class:`PersonalKey` so that printing, logging or serialising the session never shows the
value. The provider that uses one is built for a single request and dropped; it never
enters ``st.cache_resource``, the environment, a log, a report or an export.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any

from app.content import REPO_URL
from src.models.api_errors import ApiFailure
from src.models.llm import LLMError, LLMResponse

ENV_HOSTED = "BIOCOPILOT_HOSTED"

AI_STUDIO_KEY_URL = "https://aistudio.google.com/apikey"
QUICKSTART_URL = f"{REPO_URL}#quickstart"
RATE_LIMITS_URL = "https://ai.google.dev/gemini-api/docs/rate-limits"
GEMINI_TERMS_URL = "https://aistudio.google.com/docs/terms"
DATA_PRIVACY_URL = f"{REPO_URL}/blob/main/docs/data-privacy.md"

EXAMPLE, LIVE, PERSONAL, LOCAL = "example", "live", "personal", "local"


@dataclass(frozen=True)
class AccessMode:
    id: str
    label: str
    hosted_label: str
    available: bool
    summary: str


MODES: tuple[AccessMode, ...] = (
    AccessMode(
        id=EXAMPLE,
        label="Historical example (offline)",
        hosted_label="Historical example (offline)",
        available=True,
        summary="A complete report recorded on 2026-12-05. No API key, no network.",
    ),
    AccessMode(
        id=LIVE,
        label="Live report (Gemini)",
        hosted_label="Live report (shared free-tier key)",
        available=True,
        summary=(
            "Your question against the precomputed prediction, written by Gemini with the "
            "API key configured on the server."
        ),
    ),
    AccessMode(
        id=PERSONAL,
        label="Personal API key",
        hosted_label="Personal API key",
        available=True,
        summary=(
            "Your question, written by Gemini with your own API key, held for this browser "
            "session only. Its quota is your project's, separate from the shared key."
        ),
    ),
    AccessMode(
        id=LOCAL,
        label="Install locally",
        hosted_label="Install locally",
        available=True,
        summary="Run the app on your own machine with your own Gemini API key.",
    ),
)
MODE_IDS = tuple(m.id for m in MODES)


def is_hosted(env: Mapping[str, str]) -> bool:
    """``BIOCOPILOT_HOSTED=1`` (or true/on/yes): the app runs on the hosting service.

    It describes the live key as the shared one and, since Step 5, enforces hosted mode
    (``app.hosting_mode``): a runtime index, bounded retrieval, no index saving. Without it
    the app describes a local install, where the key in ``GEMINI_API_KEY`` belongs to
    whoever started Streamlit.
    """
    from app.hosting_mode import is_hosted as _is_hosted

    return _is_hosted(env)


def mode_label(mode_id: str, hosted: bool) -> str:
    mode = next(m for m in MODES if m.id == mode_id)
    return mode.hosted_label if hosted else mode.label


def mode_from_param(value: str | None) -> str:
    return value if value in MODE_IDS else EXAMPLE


PERSONAL_INTRO = (
    "Use your own Gemini API key for live reports. Requests made with it count against your "
    "own Google project's quota, not the shared free-tier key, and a failure with your key "
    "never falls back to the shared one."
)
PERSONAL_KEY_STEPS = (
    f"1. Open [Google AI Studio]({AI_STUDIO_KEY_URL}) and sign in with your Google account.\n"
    "2. Choose **Create API key** and pick, or create, a Google Cloud project for it.\n"
    "3. Copy the key and paste it below. A project without a billing account stays on the "
    "free tier."
)
#: Shown beside the field, before a key is entered. Each sentence is a test assertion.
PERSONAL_DISCLOSURE = (
    "**Before you enter a key.** Your key is **transmitted to the server hosting this app** "
    "and sent from there to Google with each report you generate. It is held in this "
    "browser session's memory only: never logged, written to disk, cached across sessions, "
    "or placed in a report, its provenance or an export, and it is gone when you remove it "
    "or close the session. Your question and the retrieved abstracts go to Google under "
    "**Google's Gemini API data-use terms** for your key's project, which differ between "
    "unpaid and paid use. **You are responsible for your own project's billing "
    "configuration and any costs** — whether the key is free-tier or paid is decided in "
    "your Google project, not by this app. Whatever the key, **do not submit patient "
    "information, confidential research or unpublished sensitive data**."
)
PERSONAL_NOT_READY = (
    "This server cannot complete a live report at the moment (see below), so a personal key "
    "could not be used here. Nothing has been asked for or sent."
)

#: Prefix of the key field's widget keys (the suffix is a nonce bumped on every change).
KEY_WIDGET_PREFIX = "personal_key_input_"


def key_source(mode_id: str, hosted: bool) -> str:
    """What a report records about the key that wrote it — the kind, never the value.

    ``personal``: a visitor's own key. ``shared``: the hosted app's shared free-tier key.
    ``local_environment``: the key in the environment of a local install, which belongs to
    whoever started it and must not be described as the hosted shared key.
    """
    if mode_id == PERSONAL:
        return "personal"
    return "shared" if hosted else "local_environment"


#: Longest string accepted as a key. Real keys are far shorter; this only bounds input.
MAX_KEY_LENGTH = 200


class PersonalKey:
    """A personal API key, held for one browser session.

    The value is reachable only through :meth:`reveal`, which is called once per request
    to build that request's provider. ``repr``/``str`` never show it, so a session-state
    dump or a log line that formats this object cannot leak it, and it refuses to be
    pickled, so it cannot be written to disk or into a cross-session cache by accident.
    """

    __slots__ = ("_value",)

    def __init__(self, value: str):
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "PersonalKey(<hidden>)"

    __str__ = __repr__

    def __reduce__(self):
        raise TypeError("a personal API key is session-only and cannot be serialised")

    def __eq__(self, other: object) -> bool:  # identity only: never compare secrets
        return self is other

    __hash__ = object.__hash__


def check_key(value: str | None) -> tuple[PersonalKey | None, str | None]:
    """A cleaned key, or a message saying why the input cannot be a key.

    Only the shape is checked, so obvious paste mistakes are caught before any request;
    whether Google accepts the key is learnt from the first report. Messages never echo
    the input.
    """
    cleaned = (value or "").strip()
    if not cleaned:
        return None, "Paste a Gemini API key first."
    if len(cleaned) > MAX_KEY_LENGTH:
        return None, "That is too long to be a Gemini API key. Nothing was stored."
    if any(c.isspace() for c in cleaned) or not cleaned.isascii() or not cleaned.isprintable():
        return None, (
            "That does not look like a Gemini API key: keys contain no spaces or line "
            "breaks. Nothing was stored."
        )
    return PersonalKey(cleaned), None


LOCAL_INSTALL_INTRO = (
    "Run BioResearch Copilot on your own machine with your own free Gemini API key. The "
    "historical example works with no key at all; live reports need the steps below."
)
LOCAL_OFFLINE_COMMANDS = """\
git clone https://github.com/Danny4277/bioresearch-copilot && cd bioresearch-copilot
python3.12 -m venv .venv && . .venv/bin/activate   # Windows: see the install guide
pip install -e ".[dev,app]"
python scripts/verify_offline.py
streamlit run app/streamlit_app.py"""
LOCAL_LIVE_COMMANDS = """\
pip install -e ".[embeddings,llm,app]"
hf auth login                            # accept embeddinggemma-300m's terms first
export GEMINI_API_KEY=...                # or .streamlit/secrets.toml, or Personal API key mode
python scripts/doctor.py --network       # checks the setup; sends no Gemini request
streamlit run app/streamlit_app.py       # each report searches Europe PMC; no index needed"""
#: Live mode on a local install: whose key it is, what limits apply, and that costs are the
#: researcher's. Each sentence is a test assertion.
LOCAL_KEY_SOURCE = "Your API key (environment or .streamlit/secrets.toml)"
LOCAL_USAGE_NOTE = (
    "**Your own key.** On this local install, live reports use your own Gemini API key "
    "and count against your own Google project's quota; this app sets no daily or "
    "per-session cap of its own. Depending on how your project is set up, for example "
    "with billing enabled, your requests may incur charges: check your account in Google "
    "AI Studio. Requests are still sent one report at a time, with timeouts and bounded "
    "retries."
)
LOCAL_KEY_NOTE = (
    "Create a key in Google AI Studio, under your own agreement with Google; check that you "
    "are eligible to use the Gemini API where you are. Keep it in your shell environment or "
    "in the git-ignored .streamlit/secrets.toml, or paste it into Personal API key mode for "
    "one browser session: the app never displays it and never writes it into a report."
)


@dataclass(frozen=True)
class Alternative:
    label: str
    detail: str
    url: str | None = None
    action: str | None = None  # an in-app mode to switch to, when there is no url


def alternatives(hosted: bool, mode: str | None = None) -> tuple[Alternative, ...]:
    """The other ways in, offered with every failure.

    In the personal-key mode the shared key is deliberately **not** offered: a failed
    personal key never leads, automatically or by suggestion, to the shared quota.
    """
    out = [
        Alternative(
            "Create a free Gemini API key",
            "In Google AI Studio, for this app's personal-key mode or a local install.",
            AI_STUDIO_KEY_URL,
        ),
    ]
    if mode != PERSONAL:
        out.append(
            Alternative(
                "Use your own key in this app",
                "Its quota is your own project's, separate from the shared key.",
                action=PERSONAL,
            )
        )
    out += [
        Alternative(
            "Install locally",
            "The GitHub quickstart: clone, install, set GEMINI_API_KEY, run.",
            QUICKSTART_URL,
        ),
        Alternative(
            "Open the historical example",
            "A complete recorded report. No API key, no waiting.",
            action=EXAMPLE,
        ),
    ]
    return tuple(out)


@dataclass(frozen=True)
class Notice:
    kind: str
    severity: str  # "error" | "warning"
    title: str
    body: str
    retry_text: str | None = None
    reset_text: str | None = None
    local_reset_text: str | None = None
    caveat: str | None = None
    #: Until when this session should not offer shared-key generation again.
    blocks_until: datetime | None = None


def _fmt(when: datetime) -> str:
    return f"{when:%a} {when.day} {when:%b %Y, %H:%M %Z}"


def _local(when: datetime, browser_tz: str | None) -> str:
    if not browser_tz:
        return "Your local time zone could not be determined, so only Pacific Time is shown."
    try:
        from zoneinfo import ZoneInfo

        local = when.astimezone(ZoneInfo(browser_tz))
    except Exception:
        return "Your local time zone could not be determined, so only Pacific Time is shown."
    return f"In your time zone ({browser_tz}) that is {_fmt(local)}."


def _seconds(value: float) -> str:
    n = max(1, math.ceil(value))
    return f"{n} second{'s' if n != 1 else ''}"


def _quota_notice(
    failure: ApiFailure | None,
    *,
    hosted: bool,
    browser_tz: str | None = None,
    message: str | None = None,
    personal: bool = False,
) -> Notice:
    """What to tell the user after a failed live report.

    ``failure`` is the classification from ``LLMError.failure``; ``None`` means the error
    did not come from the Gemini API (empty response, missing SDK, …) and ``message``, the
    already allowlisted ``LLMError`` text, is shown as it is. ``personal`` marks a request
    made with the visitor's own key, which has its own quota and its own wording.
    """
    if personal:
        whose = "your personal API key"
    else:
        whose = "the shared free-tier key" if hosted else "your Gemini API key"
    if failure is None:
        return Notice(
            kind="other",
            severity="error",
            title="The report could not be generated",
            body=message or "The language model did not return a usable report.",
        )

    kind = failure.kind
    if kind == "daily_quota":
        title = (
            "Today's shared free-tier Gemini quota is used up"
            if hosted and not personal
            else "The daily Gemini quota for your key's project is used up"
        )
        if failure.shows_reset_time:
            reset = failure.resets_at
            utc = reset.astimezone(timezone.utc)
            return Notice(
                kind=kind,
                severity="warning",
                title=title,
                body=(
                    "Google resets daily Gemini quotas at midnight Pacific Time. Live reports "
                    f"with {whose} are paused in this session until then."
                ),
                reset_text=(f"Next scheduled reset: {_fmt(reset)} ({utc.strftime('%H:%M')} UTC)."),
                local_reset_text=_local(reset, browser_tz),
                caveat=(
                    "Capacity at the reset is not guaranteed: Google states that specified "
                    "rate limits are not guaranteed and actual capacity may vary."
                ),
                blocks_until=reset,
            )
        return Notice(
            kind=kind,
            severity="warning",
            title=title,
            body=(
                "Google resets daily Gemini quotas at midnight Pacific Time, but the reset "
                "time could not be computed on this server, so none is shown."
            ),
        )

    if kind == "rate_limit":
        retry = (
            f"Gemini asked to wait {_seconds(failure.retry_after)} before trying again."
            if failure.retry_after is not None
            else "Gemini did not say how long to wait, so no retry time is shown."
        )
        return Notice(
            kind=kind,
            severity="warning",
            title="Gemini is busy right now — this limit is temporary",
            # "Not the daily quota" only when a non-daily quota was named; a RetryInfo
            # delay on its own says when to come back, not which limit was reached.
            body=(
                f"Too many requests reached Gemini with {whose} in a short period. The limit "
                "reached is a short-window one, not the daily quota."
                if failure.quota_id
                else f"Gemini asked for a pause before the next request with {whose}. It did "
                "not say which limit was reached."
            ),
            retry_text=retry,
        )

    if kind == "quota_unknown":
        return Notice(
            kind=kind,
            severity="warning",
            title="Gemini returned a quota error that could not be identified",
            body=(
                f"Live reports with {whose} are unavailable right now. Gemini did not say "
                "whether this is a short rate limit or the daily quota, so no retry or reset "
                "time is shown."
            ),
        )

    if kind == "auth":
        if personal:
            return Notice(
                kind=kind,
                severity="error",
                title="Your personal API key was rejected",
                body=(
                    "Google did not accept the key you entered, so it has been removed from "
                    "this session. Check or create a key in Google AI Studio and enter it "
                    "again."
                ),
            )
        body = (
            "The API key configured on this server was rejected. This is a problem with the "
            "app's setup, not with your question."
            if hosted
            else "The key in GEMINI_API_KEY (or GOOGLE_API_KEY, which takes precedence) was "
            "rejected. Check it in Google AI Studio, then restart Streamlit from a shell "
            "where the corrected key is set."
        )
        return Notice(
            kind=kind,
            severity="error",
            title="The Gemini API key was rejected",
            body=body,
        )

    titles = {
        "permission": "Gemini denied access for this key's project",
        "billing": "Gemini reports a billing problem for this key's project",
        "server": "Gemini had a temporary server error",
        "timeout": "The Gemini request timed out",
        "network": "The Gemini request could not be sent",
    }
    body = failure.message
    return Notice(
        kind=kind,
        severity="warning" if failure.retryable else "error",
        title=titles.get(kind, "The report could not be generated"),
        body=body,
    )


#: Every hosting-limit notice says this, so it cannot be mistaken for a Gemini quota.
HOSTING_NOT_GEMINI = (
    "This is a limit set by this app to share its free capacity, not a Gemini quota."
)


@dataclass(frozen=True)
class FailureRecord:
    """What a failed live report needs to explain itself: the Gemini classification, the
    allowlisted message, and which of this app's own limits stopped it, if one did."""

    failure: ApiFailure | None
    message: str | None
    hosting_limit: str | None = None


def hosting_notice(
    reason: str,
    *,
    limit: int | None = None,
    resets_at: datetime | None = None,
    browser_tz: str | None = None,
    hosted: bool = True,
) -> Notice:
    """A refusal by this app's limits. ``hosted=False`` words it for a local install, where
    the switches are the researcher's own settings and there is no shared capacity.

    Reasons: ``busy``, ``budget``, ``session``,
    ``kill_switch`` (shared generation off), ``all_disabled`` (all fresh generation off),
    ``too_long``. Only ``budget`` has a reset time: it is this app's own
    counter, which restarts at midnight Pacific, so the time is known rather than guessed."""
    if not hosted and reason in LOCAL_NOTICES:
        return LOCAL_NOTICES[reason]
    if reason == "busy":
        return Notice(
            kind="hosting_busy",
            severity="warning",
            title="Another report is being generated right now",
            body=(
                "This app generates one report at a time, for every visitor and every key. "
                f"Try again in a minute or two; nothing was sent. {HOSTING_NOT_GEMINI}"
            ),
        )
    if reason == "budget":
        reset = resets_at
        return Notice(
            kind="hosting_budget",
            severity="warning",
            title="This app's daily budget for the shared key is used up",
            body=(
                f"The app allows {limit} Gemini requests a day with the shared key, retries "
                "included, and today's are spent. Your own key is not affected. "
                f"{HOSTING_NOT_GEMINI}"
            ),
            reset_text=(
                f"The app's budget restarts at {_fmt(reset)} "
                f"({reset.astimezone(timezone.utc):%H:%M} UTC)."
                if reset
                else None
            ),
            local_reset_text=_local(reset, browser_tz) if reset else None,
            caveat=(
                "This app's counters are held in memory and also restart when the app does; "
                "they are a courtesy limit, not a guarantee of capacity."
            ),
        )
    if reason == "session":
        return Notice(
            kind="hosting_session",
            severity="warning",
            title=f"You have used this session's {limit} shared-key reports",
            body=(
                "Each visit can generate a few new reports with the shared key so it lasts "
                "for everyone. Suggested questions already answered may still open from the "
                f"cache. {HOSTING_NOT_GEMINI}"
            ),
        )
    if reason == "kill_switch":
        return Notice(
            kind="hosting_kill_switch",
            severity="warning",
            title="Live reports with the shared key are switched off",
            body=(
                "The administrator has paused shared-key generation. The historical example, "
                f"cached reports, your own key and a local install still work. {HOSTING_NOT_GEMINI}"
            ),
        )
    if reason == "all_disabled":
        return Notice(
            kind="hosting_all_disabled",
            severity="warning",
            title="New reports are switched off",
            body=(
                "The administrator has paused all new report generation, with the shared key "
                "and with personal keys. The historical example, cached reports and a local "
                f"install still work. {HOSTING_NOT_GEMINI}"
            ),
        )
    if reason == "too_long":
        return Notice(
            kind="hosting_too_long",
            severity="error",
            title=f"Questions are limited to {limit:,} characters",
            body="Shorten the question and try again. Nothing was sent.",
        )
    raise ValueError(f"unknown hosting limit {reason!r}")


LOCAL_NOT_GEMINI = "This is a setting of this install, not a Gemini quota."
#: The same refusals on a local install. The budget and session allowance never apply there.
LOCAL_NOTICES = {
    "busy": Notice(
        kind="hosting_busy",
        severity="warning",
        title="Another report is being generated right now",
        body=(
            "The app generates one report at a time. Wait for the other one to finish; "
            f"nothing was sent. {LOCAL_NOT_GEMINI}"
        ),
    ),
    "kill_switch": Notice(
        kind="hosting_kill_switch",
        severity="warning",
        title="Live reports with the configured key are switched off",
        body=(
            "BIOCOPILOT_DISABLE_SHARED_GENERATION is set for this install, so the key in the "
            "environment or .streamlit/secrets.toml is not used. Unset it and reload to "
            "resume. The historical example and Personal API key mode still work. "
            f"{LOCAL_NOT_GEMINI}"
        ),
    ),
    "all_disabled": Notice(
        kind="hosting_all_disabled",
        severity="warning",
        title="New reports are switched off",
        body=(
            "BIOCOPILOT_DISABLE_ALL_GENERATION is set for this install, so no new report is "
            "generated with any key. Unset it and reload to resume. The historical example "
            f"still works. {LOCAL_NOT_GEMINI}"
        ),
    ),
}

NO_FALLBACK = "The shared key was not used instead."


def quota_notice(
    failure: ApiFailure | None,
    *,
    hosted: bool,
    browser_tz: str | None = None,
    message: str | None = None,
    personal: bool = False,
) -> Notice:
    """What to tell the user after a failed live report (see ``_quota_notice``).

    For a personal key every notice says the shared key was not used instead, and a daily
    pause says how it ends early: it belongs to the key's project, so a different key
    starts fresh.
    """
    notice = _quota_notice(
        failure, hosted=hosted, browser_tz=browser_tz, message=message, personal=personal
    )
    if not personal:
        return notice
    body = notice.body
    if notice.blocks_until is not None:
        body += " Removing this key or entering a different one ends the pause."
    if NO_FALLBACK not in body:
        body += f" {NO_FALLBACK}"
    return replace(notice, body=body)


def scrub(text: str, secret: str | None) -> str:
    """``text`` with ``secret`` replaced, for messages built while a personal key is in use.

    ``api_errors.redact`` already masks key-shaped strings; this also catches a key whose
    shape it does not recognise.
    """
    return text.replace(secret, "[redacted]") if secret else text


class FailureRecorder:
    """Wraps a provider for one request and keeps the classification of its failure.

    The provider object itself is shared across sessions (``st.cache_resource``), so
    reading a failure off it would race with other visitors. This wrapper is created per
    request, so what it records belongs to this session alone.
    """

    def __init__(
        self,
        inner: Any,
        secret: str | None = None,
        before_attempt: Any = None,
        deadline_s: float | None = None,
        clock: Any = time.monotonic,
    ):
        self._inner = inner
        # The whole report's time for Gemini, from its first request: retries and a
        # re-ask after malformed output share it.
        self._deadline_s = deadline_s
        self._deadline: float | None = None
        self._clock = clock
        # Called before every outbound attempt of this request (shared-key budget and kill
        # switch). Injected per request, so the shared provider object is never modified.
        self._before_attempt = before_attempt
        #: Set when one of this app's own limits stopped the request (``HostingLimit``).
        self.hosting_limit: str | None = None
        # A personal key, only to scrub it from what is recorded, whatever its shape. Held
        # for this one request: ``forget`` drops it.
        self._secret = secret
        self.name = getattr(inner, "name", "unknown")
        self.model_id = getattr(inner, "model_id", "unknown")
        self.failure: ApiFailure | None = None
        self.error_message: str | None = None

    def add_before_attempt(self, fn: Any) -> None:
        """Also call ``fn`` before every outbound attempt, after the existing hook (so a
        limit that refuses the attempt stops it before ``fn`` runs)."""
        previous = self._before_attempt

        def chained() -> None:
            if previous is not None:
                previous()
            fn()

        self._before_attempt = chained

    def generate_json(self, **kwargs: Any) -> LLMResponse:
        if self._before_attempt is not None:
            kwargs["before_attempt"] = self._before_attempt
        if self._deadline_s is not None:
            if self._deadline is None:
                self._deadline = self._clock() + self._deadline_s
            kwargs["deadline"] = self._deadline
        try:
            return self._inner.generate_json(**kwargs)
        except LLMError as e:
            reason = getattr(e, "reason", None)
            if reason is not None:  # app.limits.HostingLimit
                self.hosting_limit = reason
            failure = e.failure
            if failure is not None and failure.detail:
                failure = replace(failure, detail=scrub(failure.detail, self._secret))
            self.failure = failure
            self.error_message = scrub(str(e), self._secret)
            raise

    def forget(self) -> None:
        self._secret = None


def blocked(until: datetime | None, now: datetime | None = None) -> bool:
    if until is None:
        return False
    return (now or datetime.now(timezone.utc)) < until


#: The quota a generation mode draws on. Pauses are kept per scope, so exhausting one
#: key's daily quota never pauses a mode that uses a different key.
SHARED = "shared"
PERSONAL_SCOPE = "personal"
_SCOPES = {LIVE: SHARED, PERSONAL: PERSONAL_SCOPE}


def scope_for(mode_id: str) -> str | None:
    """The quota scope of a generation mode; ``None`` for modes that never call Gemini."""
    return _SCOPES.get(mode_id)


@dataclass(frozen=True)
class Pause:
    """Established daily exhaustion of one scope's quota, for one browser session."""

    until: datetime
    key: str  # the request whose failure established it
    failure: ApiFailure


def pause_for(failure: ApiFailure | None, key: str) -> Pause | None:
    """A pause only for established daily exhaustion with a computed reset; else none."""
    if failure is None or not failure.shows_reset_time:
        return None
    return Pause(until=failure.resets_at, key=key, failure=failure)


def active_pause(
    pauses: dict[str, Pause], scope: str | None, now: datetime | None = None
) -> Pause | None:
    """The scope's pause if it has not reached its reset; an expired one is dropped.

    Called on every script run, so the pause is re-evaluated on each interaction and ends
    at the reset without anything having to clear it.
    """
    pause = pauses.get(scope) if scope else None
    if pause is None:
        return None
    if blocked(pause.until, now):
        return pause
    del pauses[scope]
    return None
