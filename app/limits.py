"""Hosting limits and the suggested-question report cache (v0.1.1 Step 4).

Everything here is process-wide, in memory and thread-safe: Streamlit runs each visitor's
script on its own thread, so two visitors can press Generate at the same instant. One
``Hosting`` object per process holds it all (``app.resources.hosting``).

**These counters are not a financial safeguard.** They reset to zero whenever the hosting
process restarts, redeploys or sleeps, so a day's real total can exceed the budget across
restarts. The safeguard that holds is structural: the shared key belongs to a dedicated
free-tier Gemini project with **no billing account linked**, so there is nothing for an
overrun to charge. These limits are a courtesy brake on our own traffic.

No Streamlit import: every rule is unit-testable with an injected clock.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from src.models.api_errors import ApiFailure
from src.models.llm import LLMError

PACIFIC = ZoneInfo("America/Los_Angeles")
Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def next_pacific_midnight(now: datetime) -> datetime:
    """The next 00:00 America/Los_Angeles after ``now``, DST-aware, as an aware datetime."""
    local = now.astimezone(PACIFIC)
    tomorrow = local.date() + timedelta(days=1)
    return datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=PACIFIC)


def pacific_day(now: datetime) -> date:
    return now.astimezone(PACIFIC).date()


# ----------------------------------------------------------------------------- config

ENV_MAX_CONCURRENT = "BIOCOPILOT_MAX_CONCURRENT_GENERATIONS"
ENV_SHARED_DAILY = "BIOCOPILOT_SHARED_DAILY_REQUESTS"
ENV_SESSION_SHARED = "BIOCOPILOT_SESSION_SHARED_REPORTS"
ENV_MAX_QUESTION = "BIOCOPILOT_MAX_QUESTION_CHARS"
ENV_MAX_OUTPUT_TOKENS = "BIOCOPILOT_MAX_OUTPUT_TOKENS"
ENV_KILL_SWITCH = "BIOCOPILOT_KILL_SWITCH"
ENV_CACHE_SIZE = "BIOCOPILOT_CACHE_MAX_REPORTS"
ENV_CACHE_TTL_HOURS = "BIOCOPILOT_CACHE_TTL_HOURS"

#: Output tokens: the pipeline's long-standing 8192, never below what a full report needs
#: and never above what the model accepts. A report that reaches the limit is marked
#: incomplete by the pipeline, never shown as complete.
OUTPUT_TOKENS_DEFAULT, OUTPUT_TOKENS_MIN, OUTPUT_TOKENS_MAX = 8192, 4096, 32768


def _int(env: Mapping[str, str], name: str, default: int, lo: int, hi: int) -> int:
    """A bounded integer setting. Unparsable or out-of-range values fall back to the
    default rather than to something looser."""
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if lo <= value <= hi else default


@dataclass(frozen=True)
class LimitsConfig:
    #: Fresh report generations running at once, process-wide, both key types together.
    max_concurrent: int = 1
    #: Outbound Gemini requests per Pacific day with the shared key, retries included.
    shared_daily_requests: int = 100
    #: Fresh shared-key reports one browser session may start. Cached reports are free.
    session_shared_reports: int = 3
    max_question_chars: int = 2000
    max_output_tokens: int = OUTPUT_TOKENS_DEFAULT
    cache_max_reports: int = 20
    cache_ttl: timedelta = timedelta(hours=24)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> LimitsConfig:
        env = os.environ if env is None else env
        d = cls()
        return cls(
            max_concurrent=_int(env, ENV_MAX_CONCURRENT, d.max_concurrent, 1, 8),
            shared_daily_requests=_int(env, ENV_SHARED_DAILY, d.shared_daily_requests, 0, 100_000),
            session_shared_reports=_int(
                env, ENV_SESSION_SHARED, d.session_shared_reports, 0, 1_000
            ),
            max_question_chars=_int(env, ENV_MAX_QUESTION, d.max_question_chars, 50, 20_000),
            max_output_tokens=_int(
                env,
                ENV_MAX_OUTPUT_TOKENS,
                d.max_output_tokens,
                OUTPUT_TOKENS_MIN,
                OUTPUT_TOKENS_MAX,
            ),
            cache_max_reports=_int(env, ENV_CACHE_SIZE, d.cache_max_reports, 0, 500),
            cache_ttl=timedelta(
                hours=_int(
                    env, ENV_CACHE_TTL_HOURS, int(d.cache_ttl.total_seconds() // 3600), 1, 24 * 7
                )
            ),
        )


def kill_switch_on(*sources: Mapping[str, Any] | None) -> bool:
    """True when any source sets ``BIOCOPILOT_KILL_SWITCH`` to 1/true/on/yes.

    Read on every script run (from the environment and from Streamlit secrets), so an
    administrator can stop shared-key generation without a redeploy.
    """
    for source in sources:
        if source is None:
            continue
        try:  # st.secrets raises on any access when there is no secrets file
            value = source.get(ENV_KILL_SWITCH)
        except Exception:
            continue
        if str(value).strip().lower() in ("1", "true", "on", "yes"):
            return True
    return False


# ----------------------------------------------------------------------------- refusals


class HostingLimit(LLMError):
    """A request refused or stopped by **this app's** limits, not by Google.

    ``reason`` is one of ``busy``, ``budget``, ``kill_switch``. Raised from inside a
    request when a limit is reached between attempts, so the pipeline records it as an
    LLM error with this fixed message and no Gemini call is made.
    """

    MESSAGES = {
        "budget": "Stopped by this app's daily request budget for the shared key "
        "(a hosting limit, not a Gemini quota).",
        "kill_switch": "Shared-key generation was switched off by the administrator "
        "(a hosting limit, not a Gemini quota).",
        "busy": "Another report was being generated (a hosting limit, not a Gemini quota).",
    }

    def __init__(self, reason: str):
        super().__init__(self.MESSAGES[reason], retryable=False)
        self.reason = reason


# ----------------------------------------------------------------------------- concurrency


class GenerationGate:
    """At most ``limit`` fresh generations at once, process-wide. Never blocks."""

    def __init__(self, limit: int):
        self.limit = limit
        self._lock = threading.Lock()
        self._active = 0

    @property
    def active(self) -> int:
        with self._lock:
            return self._active

    def try_acquire(self) -> bool:
        with self._lock:
            if self._active >= self.limit:
                return False
            self._active += 1
            return True

    def release(self) -> None:
        with self._lock:
            if self._active <= 0:
                raise RuntimeError("generation slot released more often than acquired")
            self._active -= 1

    @contextmanager
    def slot(self) -> Iterator[bool]:
        """``with gate.slot() as got:`` — ``got`` is False when busy. A slot taken here is
        released however the block exits: return, exception or ``st.rerun``."""
        got = self.try_acquire()
        try:
            yield got
        finally:
            if got:
                self.release()


# ----------------------------------------------------------------------------- budget


class DailyBudget:
    """Outbound shared-key requests per Pacific day. ``reserve`` is atomic: concurrent
    callers can never together exceed the limit."""

    def __init__(self, limit: int, clock: Clock = utc_now):
        self.limit = limit
        self._clock = clock
        self._lock = threading.Lock()
        self._day = pacific_day(clock())
        self._used = 0

    def _roll(self) -> None:  # caller holds the lock
        today = pacific_day(self._clock())
        if today != self._day:
            self._day, self._used = today, 0

    def reserve(self) -> bool:
        with self._lock:
            self._roll()
            if self._used >= self.limit:
                return False
            self._used += 1
            return True

    @property
    def used(self) -> int:
        with self._lock:
            self._roll()
            return self._used

    @property
    def remaining(self) -> int:
        with self._lock:
            self._roll()
            return max(0, self.limit - self._used)

    def resets_at(self) -> datetime:
        return next_pacific_midnight(self._clock())


# ----------------------------------------------------------------------------- shared pause


class SharedPause:
    """Established daily exhaustion of the shared key, seen by every session.

    Set only from an ``ApiFailure`` whose ``shows_reset_time`` is true; ends at that
    failure's scheduled Pacific reset, checked against the clock on every read.
    """

    def __init__(self, clock: Clock = utc_now):
        self._clock = clock
        self._lock = threading.Lock()
        self._failure: ApiFailure | None = None

    def record(self, failure: ApiFailure | None) -> bool:
        if failure is None or not failure.shows_reset_time:
            return False
        with self._lock:
            # Never shortened by a later, earlier-dated report of the same exhaustion.
            if self._failure is None or failure.resets_at > self._failure.resets_at:
                self._failure = failure
        return True

    def current(self) -> ApiFailure | None:
        with self._lock:
            if self._failure is not None and self._clock() >= self._failure.resets_at:
                self._failure = None
            return self._failure


# ----------------------------------------------------------------------------- cache


@dataclass(frozen=True)
class CacheIdentity:
    """Everything that, if changed, must produce a different report.

    The question is identified by the id of a predefined suggested question, never by
    free text.
    """

    question_id: str
    prediction_version: str
    prompt_version: str
    prompt_sha256: str
    retrieval: tuple[tuple[str, Any], ...]
    embedding_model: str
    index_version: str
    gemini_model: str
    generation: tuple[tuple[str, Any], ...]

    def digest(self) -> str:
        blob = json.dumps(self.__dict__, sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()


@dataclass(frozen=True)
class CachedReport:
    report: Any  # ResearchReport; kept untouched, handed out as deep copies
    identity: CacheIdentity
    stored_at: datetime


@dataclass(frozen=True)
class CacheServing:
    """How a served report is labelled, in the app and in both exports."""

    generated_at: str  # the report's own created_at, unchanged
    cached_at: str
    identity_sha256: str

    @property
    def label(self) -> str:
        return (
            f"Served from cache. Generated {self.generated_at} (UTC); not regenerated. "
            "Cached reports are shared between visitors and exist only for the predefined "
            "suggested questions."
        )

    def as_dict(self) -> dict[str, str]:
        return {
            "label": self.label,
            "generated_at": self.generated_at,
            "cached_at": self.cached_at,
            "cache_identity_sha256": self.identity_sha256,
        }


class ReportCache:
    """Bounded, TTL'd, in-memory, process-wide. Only complete shared-key reports for the
    predefined suggested questions are ever put here (enforced by the caller *and* here:
    ``put`` refuses anything not ``complete``)."""

    def __init__(self, max_reports: int, ttl: timedelta, clock: Clock = utc_now):
        self.max_reports = max_reports
        self.ttl = ttl
        self._clock = clock
        self._lock = threading.Lock()
        self._items: OrderedDict[str, CachedReport] = OrderedDict()

    def __len__(self) -> int:
        with self._lock:
            self._expire()
            return len(self._items)

    def _expire(self) -> None:  # caller holds the lock
        now = self._clock()
        for key in [k for k, v in self._items.items() if now - v.stored_at >= self.ttl]:
            del self._items[key]

    def get(self, identity: CacheIdentity) -> tuple[Any, CacheServing] | None:
        key = identity.digest()
        with self._lock:
            self._expire()
            item = self._items.get(key)
            if item is None:
                return None
            self._items.move_to_end(key)
            report = copy.deepcopy(item.report)
        return report, CacheServing(
            generated_at=report.created_at,
            cached_at=item.stored_at.isoformat(timespec="seconds"),
            identity_sha256=key,
        )

    def contains(self, identity: CacheIdentity) -> bool:
        with self._lock:
            self._expire()
            return identity.digest() in self._items

    def put(self, identity: CacheIdentity, report: Any) -> bool:
        if self.max_reports <= 0 or getattr(report, "status", None) != "complete":
            return False
        generation = getattr(report, "generation", None)
        if generation is None or generation.settings.get("key_source") != "shared":
            return False  # personal and local-environment reports are never shared
        key = identity.digest()
        with self._lock:
            self._expire()
            self._items[key] = CachedReport(copy.deepcopy(report), identity, self._clock())
            self._items.move_to_end(key)
            while len(self._items) > self.max_reports:
                self._items.popitem(last=False)
        return True

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


# ----------------------------------------------------------------------------- per process


@dataclass
class Hosting:
    """All process-wide limit state. One per process; a restart starts from zero."""

    config: LimitsConfig
    clock: Clock = utc_now
    gate: GenerationGate = field(init=False)
    budget: DailyBudget = field(init=False)
    shared_pause: SharedPause = field(init=False)
    cache: ReportCache = field(init=False)

    def __post_init__(self) -> None:
        self.gate = GenerationGate(self.config.max_concurrent)
        self.budget = DailyBudget(self.config.shared_daily_requests, self._now)
        self.shared_pause = SharedPause(self._now)
        self.cache = ReportCache(self.config.cache_max_reports, self.config.cache_ttl, self._now)

    def _now(self) -> datetime:  # indirection so tests can swap ``clock`` later
        return self.clock()

    def shared_attempt_guard(self, kill_switch: Callable[[], bool]) -> Callable[[], None]:
        """Called before **every** outbound shared-key attempt, retries included.

        Checks the kill switch, then atomically reserves one request from the daily
        budget; raises ``HostingLimit`` instead of letting the attempt go out.
        """

        def guard() -> None:
            if kill_switch():
                raise HostingLimit("kill_switch")
            if not self.budget.reserve():
                raise HostingLimit("budget")

        return guard


# ----------------------------------------------------------------------------- eligibility

#: The only settings a cached report may have been generated with: the app's defaults.
APPROVED_SETTINGS = {"k": 12, "fetch": True, "save": False}


def suggested_question_id(question: str, suggestions: tuple[tuple[str, str], ...]) -> str | None:
    """The label of the predefined suggested question ``question`` is, or ``None``.

    Exact text after whitespace normalisation: an edited suggestion is a visitor's own
    question and is never cached.
    """
    norm = " ".join(question.split())
    for label, text in suggestions:
        if norm == " ".join(text.split()):
            return label
    return None


def prediction_version(provenance: Any) -> str:
    fields = {
        "model_id": provenance.model_id,
        "decoding": provenance.decoding,
        "source_commit": provenance.source_commit,
        "file_sha256": dict(sorted(provenance.file_sha256.items())),
    }
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def cache_identity(
    *,
    question: str,
    settings: Mapping[str, Any],
    suggestions: tuple[tuple[str, str], ...],
    provenance: Any,
    prompt_version: str,
    prompt_sha256: str,
    pipeline_config: Any,
    embedding_model: str,
    index_version: str,
    gemini_model: str,
) -> CacheIdentity | None:
    """The identity a report would be cached under, or ``None`` if it is not eligible:
    only a predefined suggested question, with the approved settings, on the shared key."""
    if settings.get("key_source") != "shared":
        return None
    if any(settings.get(k) != v for k, v in APPROVED_SETTINGS.items()):
        return None
    question_id = suggested_question_id(question, suggestions)
    if question_id is None:
        return None
    c = pipeline_config
    return CacheIdentity(
        question_id=question_id,
        prediction_version=prediction_version(provenance),
        prompt_version=prompt_version,
        prompt_sha256=prompt_sha256,
        retrieval=(
            ("k", c.k),
            ("fetch", c.fetch),
            ("max_results_per_query", c.max_results_per_query),
            ("genes_per_group", c.genes_per_group),
            ("min_evidence", c.min_evidence),
            ("max_abstract_chars", c.max_abstract_chars),
        ),
        embedding_model=embedding_model,
        index_version=index_version,
        gemini_model=gemini_model,
        generation=(
            ("temperature", c.temperature),
            ("max_output_tokens", c.max_output_tokens),
            ("max_attempts", c.max_attempts),
        ),
    )
