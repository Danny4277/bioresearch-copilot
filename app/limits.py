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
#: Administrator switches, read on every run and before every outbound attempt.
#: Shared: stops fresh shared-key reports; personal keys, cached reports and the example
#: keep working. All: stops every fresh report, shared and personal; cached reports and the
#: example keep working.
ENV_DISABLE_SHARED = "BIOCOPILOT_DISABLE_SHARED_GENERATION"
ENV_DISABLE_ALL = "BIOCOPILOT_DISABLE_ALL_GENERATION"
ENV_CACHE_SIZE = "BIOCOPILOT_CACHE_MAX_REPORTS"
#: v2 (Step 6): only reports with complete literature retrieval are cached. Entries made
#: under v1, which accepted reports with failed Europe PMC queries, are never served.
# Bumped for Phase 5A: the default ranking strategy changed, so entries cached under the
# released strategy must not be reused.
# 4 (Phase 6B): the identity now carries the selected prediction's whole biology, its model
# revision, its decoder metadata and what its decoded numbers represent. Every key written
# under version 3 is wrong rather than stale -- a version-3 key cannot distinguish two
# artifacts whose files match and whose cell lines differ -- so the version is bumped and
# nothing cached before this change is ever served again.
CACHE_VERSION = "4"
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
    #: **Provisional**: a placeholder until the dedicated project's actual free-tier
    #: quota has been read in AI Studio; set it below that quota, never above.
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


def switch_on(name: str, *sources: Mapping[str, Any] | None) -> bool:
    """True when any source sets the switch ``name`` (``ENV_DISABLE_SHARED`` or
    ``ENV_DISABLE_ALL``) to 1/true/on/yes.

    Read on every script run (from the environment and from Streamlit secrets), so an
    administrator can stop generation without a redeploy.
    """
    for source in sources:
        if source is None:
            continue
        try:  # st.secrets raises on any access when there is no secrets file
            value = source.get(name)
        except Exception:
            continue
        if str(value).strip().lower() in ("1", "true", "on", "yes"):
            return True
    return False


# ----------------------------------------------------------------------------- refusals


class HostingLimit(LLMError):
    """A request refused or stopped by **this app's** limits, not by Google.

    ``reason`` is one of ``busy``, ``budget``, ``kill_switch`` (shared generation off),
    ``all_disabled`` (all fresh generation off). Raised from inside a
    request when a limit is reached between attempts, so the pipeline records it as an
    LLM error with this fixed message and no Gemini call is made.
    """

    MESSAGES = {
        "budget": "Stopped by this app's daily request budget for the shared key "
        "(a hosting limit, not a Gemini quota).",
        "kill_switch": "Shared-key generation was switched off by the administrator "
        "(a hosting limit, not a Gemini quota).",
        "all_disabled": "All new report generation was switched off by the administrator "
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
    free text. ``cache_version`` changes when what may be cached changes, so entries stored
    under an earlier rule are never served again.
    """

    question_id: str
    prediction_version: str
    #: The selected prediction's report-affecting provenance, from
    #: ``PredictionSelection.cache_fields``: its verified identity, biological context, model
    #: revision, decoder metadata, direction reference and declared limitations.
    #: ``prediction_version`` alone cannot separate two artifacts whose files are identical
    #: and whose biology is not.
    prediction_identity: tuple[tuple[str, str], ...]
    prompt_version: str
    prompt_sha256: str
    retrieval: tuple[tuple[str, Any], ...]
    embedding_model: str
    index_version: str
    gemini_model: str
    generation: tuple[tuple[str, Any], ...]
    cache_version: str = ""

    def digest(self) -> str:
        blob = json.dumps(self.__dict__, sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()


def cache_refusal(report: Any) -> str | None:
    """Why ``report`` may not enter the shared cache, or ``None`` if it may.

    Only a report that passed every check unaided is shared with other visitors: status
    ``complete`` (so not cut off at the token limit, not invalid, not an LLM error, not
    insufficient evidence), generated with the hosted shared key, with no generation error,
    and with **no** validation issue at all. The validator repairs what it can (removes an
    unretrieved citation or an unverified quotation, drops an item, flags a prediction
    mismatch); a repaired report is still shown to the visitor who asked, but it is never
    cached for anyone else. Likewise a report whose literature retrieval was not complete
    (any planned Europe PMC query failed, was cut short or was not run), even when its
    generation and validation succeeded.
    """
    if getattr(report, "status", None) != "complete":
        return "not complete"
    generation = getattr(report, "generation", None)
    if generation is None:
        return "no generation record"
    if generation.settings.get("key_source") != "shared":
        return "not generated with the shared key"
    if generation.error:
        return "generation error recorded"
    retrieval = getattr(report, "retrieval", None)
    coverage = getattr(retrieval, "literature_coverage", None)
    if coverage != "complete":
        # Failed, cut short, not run, not searched or not recorded: other visitors would
        # get a report built on less literature than the method plans.
        return f"literature retrieval {coverage or 'not recorded'}"
    v = getattr(report, "validation", None)
    if v is None:
        return "no validation record"
    if v.issues:
        return "validation issues: " + ", ".join(sorted({i.kind for i in v.issues}))
    if v.items_dropped:
        return "items dropped by validation"
    if v.excerpts_verified != v.excerpts_checked:
        return "unverified excerpts"
    return None


@dataclass(frozen=True)
class CachedReport:
    """A report frozen as its JSON text: an immutable ``str``. Every visitor gets a new
    object parsed from it, so nothing a session does to its copy reaches the cache or
    another session, and every serve is re-validated against the report schema."""

    model: type
    blob: str
    sha256: str
    identity: CacheIdentity
    stored_at: datetime

    def thaw(self) -> Any:
        if hashlib.sha256(self.blob.encode()).hexdigest() != self.sha256:
            raise RuntimeError("cached report changed after it was stored")
        return self.model.model_validate_json(self.blob)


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
    """Bounded, TTL'd, in-memory, process-wide. Only clean, complete shared-key reports
    for the predefined suggested questions are ever put here (enforced by the caller *and*
    here: ``put`` applies ``cache_refusal``)."""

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
        report = item.thaw()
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
        """Store ``report`` if ``cache_refusal`` allows it; personal and local-environment
        reports, incomplete reports and reports with any validation issue are refused."""
        if self.max_reports <= 0 or cache_refusal(report) is not None:
            return False
        blob = report.model_dump_json()
        frozen = CachedReport(
            type(report),
            blob,
            hashlib.sha256(blob.encode()).hexdigest(),
            identity,
            self._clock(),
        )
        key = identity.digest()
        with self._lock:
            self._expire()
            self._items[key] = frozen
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

    def shared_attempt_guard(
        self,
        shared_off: Callable[[], bool],
        all_off: Callable[[], bool] = lambda: False,
        count_budget: bool = True,
    ) -> Callable[[], None]:
        """Called before **every** outbound attempt with the server's key, retries included.

        Checks both administrator switches, then, on a hosted deployment, atomically
        reserves one request from the daily budget; raises ``HostingLimit`` instead of
        letting the attempt go out. ``count_budget=False`` is a local install: the key is
        the researcher's own, so this app's shared-key budget does not apply (the switches
        still do, and the provider's own quota answers are still handled).
        """

        def guard() -> None:
            if all_off():
                raise HostingLimit("all_disabled")
            if shared_off():
                raise HostingLimit("kill_switch")
            if count_budget and not self.budget.reserve():
                raise HostingLimit("budget")

        return guard

    @staticmethod
    def personal_attempt_guard(all_off: Callable[[], bool]) -> Callable[[], None]:
        """Before every personal-key attempt: only the all-generation switch applies (the
        visitor's own project, quota and billing are theirs; no budget is charged)."""

        def guard() -> None:
            if all_off():
                raise HostingLimit("all_disabled")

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
    """The files-and-model digest. Kept for continuity, and **not** sufficient on its own:
    it contains no biology, so ``CacheIdentity`` also carries ``prediction_identity``."""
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
    selection: Any = None,
) -> CacheIdentity | None:
    """The identity a report would be cached under, or ``None`` if it is not eligible:
    only a predefined suggested question, with the approved settings, on the shared key.

    ``selection`` is the ``PredictionSelection`` the report is about. Pass it: without it the
    identity falls back to ``prediction_version``, which carries the model id, the decoding,
    the commit and the file digests and **no biology at all**, so two predictions with
    matching files and different declared cell lines would share a key.
    """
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
        prediction_identity=selection.cache_fields() if selection is not None else (),
        prompt_version=prompt_version,
        prompt_sha256=prompt_sha256,
        retrieval=(
            ("k", c.k),
            ("fetch", c.fetch),
            ("max_results_per_query", c.max_results_per_query),
            ("genes_per_group", c.genes_per_group),
            ("min_evidence", c.min_evidence),
            ("max_abstract_chars", c.max_abstract_chars),
            # Phase 5A: two strategies produce different evidence for the same question, so
            # a cached report must not be served across them.
            ("ranking_strategy", c.ranking_strategy),
        ),
        embedding_model=embedding_model,
        index_version=index_version,
        gemini_model=gemini_model,
        generation=(
            ("temperature", c.temperature),
            ("max_output_tokens", c.max_output_tokens),
            ("max_attempts", c.max_attempts),
        ),
        cache_version=CACHE_VERSION,
    )
