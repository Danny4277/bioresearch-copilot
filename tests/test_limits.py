"""Step 4 limits and cache, as units: no Streamlit, no network, injected clocks.

Race tests release many threads at once through a barrier, so they exercise the locks
rather than a lucky interleaving.
"""

import dataclasses
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app import limits
from app.limits import (
    PACIFIC,
    DailyBudget,
    GenerationGate,
    Hosting,
    HostingLimit,
    LimitsConfig,
    ReportCache,
    SharedPause,
)
from src.models.api_errors import ApiFailure
from src.models.llm import GeminiProvider, LLMError, MockLLMProvider
from src.pipelines.schemas import ValidationIssue, empty_llm_report
from tests.test_llm import FakeModels
from tests.test_research_pipeline import _run


class Clock:
    def __init__(self, at: datetime):
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def pacific(*args) -> datetime:
    return datetime(*args, tzinfo=PACIFIC)


def hammer(n, fn):
    """Run ``fn`` on ``n`` threads released together; return their results."""
    barrier = threading.Barrier(n)
    results = [None] * n

    def worker(i):
        barrier.wait()
        results[i] = fn()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


# ----------------------------------------------------------------------------- config


def test_defaults_are_the_approved_initial_limits():
    c = LimitsConfig.from_env({})
    assert c.max_concurrent == 1
    assert c.session_shared_reports == 3
    assert c.max_question_chars == 2000
    assert c.max_output_tokens == 8192
    assert c.cache_max_reports == 20 and c.cache_ttl == timedelta(hours=24)
    assert c.shared_daily_requests == 100


def test_settings_are_configurable_and_bad_values_never_loosen_a_limit():
    env = {
        limits.ENV_MAX_CONCURRENT: "2",
        limits.ENV_SHARED_DAILY: "40",
        limits.ENV_SESSION_SHARED: "5",
        limits.ENV_MAX_QUESTION: "1500",
        limits.ENV_MAX_OUTPUT_TOKENS: "16384",
        limits.ENV_CACHE_SIZE: "10",
        limits.ENV_CACHE_TTL_HOURS: "6",
    }
    c = LimitsConfig.from_env(env)
    assert (c.max_concurrent, c.shared_daily_requests, c.session_shared_reports) == (2, 40, 5)
    assert (c.max_question_chars, c.max_output_tokens, c.cache_max_reports) == (1500, 16384, 10)
    assert c.cache_ttl == timedelta(hours=6)
    bad = LimitsConfig.from_env(
        {
            limits.ENV_MAX_CONCURRENT: "999",  # out of range
            limits.ENV_SHARED_DAILY: "lots",  # unparsable
            limits.ENV_MAX_OUTPUT_TOKENS: "100",  # below what a full report needs
        }
    )
    assert bad.max_concurrent == 1 and bad.shared_daily_requests == 100
    assert bad.max_output_tokens == 8192


@pytest.mark.parametrize(
    "value,on",
    [("1", True), ("true", True), ("ON", True), ("0", False), ("", False), ("no", False)],
)
def test_kill_switch_values(value, on):
    assert limits.switch_on(limits.ENV_DISABLE_SHARED, {limits.ENV_DISABLE_SHARED: value}) is on


def test_kill_switch_reads_secrets_and_survives_a_missing_secrets_file():
    class NoSecrets:
        def get(self, name):
            raise FileNotFoundError("no secrets.toml")

        def __bool__(self):
            raise FileNotFoundError("no secrets.toml")

    assert not limits.switch_on(limits.ENV_DISABLE_SHARED, {}, NoSecrets(), None)
    assert limits.switch_on(limits.ENV_DISABLE_SHARED, {}, {limits.ENV_DISABLE_SHARED: "1"})


# ----------------------------------------------------------------------------- concurrency


def test_the_gate_admits_one_and_never_blocks():
    gate = GenerationGate(1)
    assert gate.try_acquire() and not gate.try_acquire()
    gate.release()
    assert gate.try_acquire()
    gate.release()
    with pytest.raises(RuntimeError):
        gate.release()


def test_a_slot_is_released_on_success_exception_and_control_flow_exceptions():
    gate = GenerationGate(1)
    with gate.slot() as got:
        assert got and gate.active == 1
    assert gate.active == 0
    with pytest.raises(ValueError), gate.slot():
        raise ValueError("pipeline crashed")
    assert gate.active == 0

    class Rerun(BaseException):  # like Streamlit's RerunException
        pass

    with pytest.raises(Rerun), gate.slot():
        raise Rerun()
    assert gate.active == 0
    gate.try_acquire()
    with gate.slot() as got:  # busy: nothing taken, so nothing released
        assert not got
    assert gate.active == 1


def test_simultaneous_visitors_never_exceed_the_concurrency_limit():
    gate = GenerationGate(1)
    peak, lock, inside = [0], threading.Lock(), [0]

    def visit():
        with gate.slot() as got:
            if got:
                with lock:
                    inside[0] += 1
                    peak[0] = max(peak[0], inside[0])
                threading.Event().wait(0.002)
                with lock:
                    inside[0] -= 1
            return got

    results = hammer(48, visit)
    assert peak[0] == 1 and gate.active == 0
    assert 1 <= sum(results) < 48


# ----------------------------------------------------------------------------- budget


def test_concurrent_reservations_never_oversubscribe_the_budget():
    budget = DailyBudget(10)
    results = hammer(64, budget.reserve)
    assert sum(results) == 10 and budget.used == 10 and budget.remaining == 0


def test_the_budget_resets_at_midnight_pacific_and_not_before():
    clock = Clock(pacific(2026, 12, 7, 23, 59, 59))
    budget = DailyBudget(2, clock)
    assert budget.reserve() and budget.reserve() and not budget.reserve()
    assert budget.resets_at() == pacific(2026, 12, 8)
    clock.at = pacific(2026, 12, 8, 0, 0, 0)
    assert budget.remaining == 2 and budget.reserve()


def test_the_reset_follows_pacific_daylight_saving():
    # 2027-03-14 is the spring-forward day: midnight is 08:00 UTC before, 07:00 UTC after.
    before = limits.next_pacific_midnight(pacific(2027, 3, 13, 12))
    after = limits.next_pacific_midnight(pacific(2027, 3, 14, 12))
    assert before.astimezone(timezone.utc).hour == 8
    assert after.astimezone(timezone.utc).hour == 7


def test_budget_counts_every_outbound_attempt_including_retries():
    class Unavailable(Exception):
        code = 503

    hosting = Hosting(LimitsConfig(shared_daily_requests=10))
    models = FakeModels([Unavailable("busy")] * 10)
    provider = GeminiProvider(
        "gemini-3.8-flash", client=SimpleNamespace(models=models), sleep=lambda s: None
    )
    guard = hosting.shared_attempt_guard(lambda: False)
    with pytest.raises(LLMError):
        provider.generate_json(system="s", prompt="p", schema={}, before_attempt=guard)
    assert len(models.calls) == 4  # one attempt and three retries
    assert hosting.budget.used == 4  # each charged


def test_a_budget_that_runs_out_mid_retry_stops_the_next_attempt():
    class Unavailable(Exception):
        code = 503

    hosting = Hosting(LimitsConfig(shared_daily_requests=2))
    models = FakeModels([Unavailable("busy")] * 10)
    provider = GeminiProvider(
        "gemini-3.8-flash", client=SimpleNamespace(models=models), sleep=lambda s: None
    )
    with pytest.raises(HostingLimit) as info:
        provider.generate_json(
            system="s",
            prompt="p",
            schema={},
            before_attempt=hosting.shared_attempt_guard(lambda: False),
        )
    assert info.value.reason == "budget" and len(models.calls) == 2
    assert "not a Gemini quota" in str(info.value)


def test_the_kill_switch_stops_a_request_between_retries():
    class Unavailable(Exception):
        code = 503

    switch = {"on": False}
    hosting = Hosting(LimitsConfig())
    models = FakeModels([Unavailable("busy")] * 10)

    def sleep(seconds):
        switch["on"] = True  # the administrator acts while we wait to retry

    provider = GeminiProvider(
        "gemini-3.8-flash", client=SimpleNamespace(models=models), sleep=sleep
    )
    with pytest.raises(HostingLimit) as info:
        provider.generate_json(
            system="s",
            prompt="p",
            schema={},
            before_attempt=hosting.shared_attempt_guard(lambda: switch["on"]),
        )
    assert info.value.reason == "kill_switch" and len(models.calls) == 1


def test_the_mock_provider_honours_the_guard_too():
    provider = MockLLMProvider([empty_llm_report("a", "b")])
    with pytest.raises(HostingLimit):
        provider.generate_json(
            system="s",
            prompt="p",
            schema={},
            before_attempt=lambda: (_ for _ in ()).throw(HostingLimit("budget")),
        )
    assert provider.calls == []


# ----------------------------------------------------------------------------- shared pause


def daily(reset):
    return ApiFailure(kind="daily_quota", message="m", retryable=False, resets_at=reset)


def test_the_shared_pause_holds_until_the_scheduled_reset_and_then_ends():
    clock = Clock(pacific(2026, 12, 7, 15, 30))
    pause = SharedPause(clock)
    reset = pacific(2026, 12, 8)
    assert pause.record(daily(reset))
    assert pause.current().resets_at == reset
    clock.at = reset - timedelta(seconds=1)
    assert pause.current() is not None
    clock.at = reset
    assert pause.current() is None


def test_only_established_daily_exhaustion_pauses_the_shared_key():
    pause = SharedPause(Clock(pacific(2026, 12, 7, 15)))
    assert not pause.record(None)
    assert not pause.record(ApiFailure(kind="rate_limit", message="m", retryable=True))
    assert not pause.record(ApiFailure(kind="quota_unknown", message="m", retryable=False))
    assert not pause.record(ApiFailure(kind="daily_quota", message="m", retryable=False))
    assert pause.current() is None


def test_a_later_report_never_shortens_the_pause():
    pause = SharedPause(Clock(pacific(2026, 12, 7, 15)))
    pause.record(daily(pacific(2026, 12, 8)))
    pause.record(daily(pacific(2026, 12, 7, 23)))
    assert pause.current().resets_at == pacific(2026, 12, 8)


# ----------------------------------------------------------------------------- restart


def test_a_process_restart_starts_every_counter_and_the_cache_from_zero():
    first = Hosting(LimitsConfig(shared_daily_requests=3))
    first.budget.reserve()
    first.shared_pause.record(daily(limits.next_pacific_midnight(limits.utc_now())))
    first.cache.put(identity(), report())
    assert first.budget.used == 1 and len(first.cache) == 1
    restarted = Hosting(LimitsConfig(shared_daily_requests=3))  # a new process
    assert restarted.budget.used == 0 and restarted.budget.remaining == 3
    assert restarted.shared_pause.current() is None and len(restarted.cache) == 0


# ----------------------------------------------------------------------------- cache


def identity(**changes):
    base = dict(
        question_id="Erythroid differentiation",
        prediction_version="p1",
        prediction_identity=(("cell_line", "K562"), ("identity", "a")),
        prompt_version="research-report-v2",
        prompt_sha256="h1",
        retrieval=(("k", 12), ("fetch", True)),
        embedding_model="google/embeddinggemma-300m",
        index_version="i1",
        gemini_model="gemini-3.8-flash",
        generation=(("max_output_tokens", 8192),),
        cache_version=limits.CACHE_VERSION,
    )
    base.update(changes)
    return limits.CacheIdentity(**base)


def _searched(provider, **cfg):
    """A pipeline run whose every planned Europe PMC query succeeded (offline)."""
    from tests.test_research_pipeline import PAPERS

    return _run(provider, fetch=True, search_fn=lambda q, max_results=25: PAPERS, **cfg)


def report(status="complete", key_source="shared"):
    r = _searched(MockLLMProvider([empty_llm_report("Cached summary.", "limit")]))
    r.status = status
    r.generation.settings["key_source"] = key_source
    return r


def test_only_complete_shared_key_reports_are_cached():
    cache = ReportCache(20, timedelta(hours=24))
    assert cache.put(identity(), report())
    assert not cache.put(identity(question_id="a"), report(key_source="personal"))
    assert not cache.put(identity(question_id="b"), report(key_source="local_environment"))
    for status in ("invalid_output", "llm_error", "insufficient_evidence"):
        assert not cache.put(identity(question_id=status), report(status=status))
    assert len(cache) == 1


def test_a_cached_report_is_served_unchanged_as_a_copy_with_its_label():
    cache = ReportCache(20, timedelta(hours=24))
    original = report()
    cache.put(identity(), original)
    served, serving = cache.get(identity())
    assert served.model_dump() == original.model_dump()  # date, provenance, citations, ...
    assert served is not original
    served.summary = "changed by a viewer"
    again, _ = cache.get(identity())
    assert again.summary == original.summary
    assert serving.generated_at == original.created_at
    assert "Served from cache" in serving.label and original.created_at in serving.label
    assert serving.as_dict()["cache_identity_sha256"] == identity().digest()


@pytest.mark.parametrize(
    "field,value",
    [
        ("question_id", "Ribosome biogenesis"),
        ("prediction_version", "p2"),
        ("prediction_identity", (("cell_line", "HepG2"), ("identity", "b"))),
        ("prompt_version", "research-report-v3"),
        ("prompt_sha256", "h2"),
        ("retrieval", (("k", 8), ("fetch", True))),
        ("embedding_model", "hashing-256"),
        ("index_version", "i2"),
        ("gemini_model", "gemini-other"),
        ("generation", (("max_output_tokens", 16384),)),
    ],
)
def test_any_change_to_the_identity_invalidates_the_cache(field, value):
    cache = ReportCache(20, timedelta(hours=24))
    cache.put(identity(), report())
    assert cache.get(identity(**{field: value})) is None
    assert cache.get(identity()) is not None


def test_entries_expire_after_the_ttl():
    clock = Clock(datetime(2026, 12, 7, 12, tzinfo=timezone.utc))
    cache = ReportCache(20, timedelta(hours=24), clock)
    cache.put(identity(), report())
    clock.at += timedelta(hours=23, minutes=59)
    assert cache.get(identity()) is not None
    clock.at += timedelta(minutes=1)
    assert cache.get(identity()) is None and len(cache) == 0


def test_the_cache_is_bounded_and_evicts_the_least_recently_used():
    cache = ReportCache(20, timedelta(hours=24))
    r = report()
    for i in range(21):
        cache.put(identity(question_id=f"q{i}"), r)
    assert len(cache) == 20
    assert cache.get(identity(question_id="q0")) is None
    cache.get(identity(question_id="q1"))  # touched: now the most recent
    cache.put(identity(question_id="q21"), r)
    assert cache.contains(identity(question_id="q1"))
    assert not cache.contains(identity(question_id="q2"))


def test_concurrent_puts_and_gets_keep_the_bound():
    cache = ReportCache(5, timedelta(hours=24))
    r = report()

    def work():
        for i in range(30):
            cache.put(identity(question_id=f"q{i % 9}"), r)
            cache.get(identity(question_id=f"q{(i + 3) % 9}"))
        return True

    assert all(hammer(16, work))
    assert len(cache) <= 5


# ----------------------------------------------------------------------------- eligibility

SUGGESTIONS = (("Erythroid differentiation", "What about erythroid differentiation?"),)
PROVENANCE = SimpleNamespace(
    model_id="m", decoding="greedy", source_commit="c", file_sha256={"a": "1"}
)
SHARED = {"k": 12, "fetch": True, "save": False, "key_source": "shared"}


def eligible(question, settings=SHARED):
    from src.pipelines.research_pipeline import PipelineConfig

    return limits.cache_identity(
        question=question,
        settings=settings,
        suggestions=SUGGESTIONS,
        provenance=PROVENANCE,
        prompt_version="v",
        prompt_sha256="h",
        pipeline_config=PipelineConfig(k=settings["k"], fetch=settings["fetch"]),
        embedding_model="e",
        index_version="i",
        gemini_model="g",
    )


def test_only_predefined_questions_with_approved_settings_on_the_shared_key_are_eligible():
    assert eligible("What about erythroid differentiation?").question_id == SUGGESTIONS[0][0]
    assert eligible("  What about   erythroid differentiation? ") is not None  # whitespace
    assert eligible("What about erythroid differentiation in my patient?") is None
    assert eligible("Something else entirely") is None
    for change in ({"k": 8}, {"fetch": False}, {"save": True}):
        assert eligible("What about erythroid differentiation?", SHARED | change) is None
    for source in ("personal", "local_environment"):
        assert (
            eligible("What about erythroid differentiation?", SHARED | {"key_source": source})
            is None
        )


def test_the_prediction_version_tracks_the_prediction_files():
    a = limits.prediction_version(PROVENANCE)
    changed = SimpleNamespace(**{**PROVENANCE.__dict__, "file_sha256": {"a": "2"}})
    assert a != limits.prediction_version(changed)


def test_the_prompt_hash_tracks_the_prompt_and_its_builder():
    from src.pipelines import research_pipeline as rp

    h = rp.prompt_template_sha256()
    assert len(h) == 64 and h == rp.prompt_template_sha256()


# ----------------------------------------------------------------------------- output tokens


class MaxTokensProvider:
    name, model_id = "stub", "stub"

    def __init__(self):
        self.calls = 0

    def generate_json(self, **kwargs):
        from src.models.llm import LLMResponse

        self.calls += 1
        # Valid JSON, yet cut off: it must still not be accepted as a complete report.
        return LLMResponse(
            text=empty_llm_report("Truncated?", "x").model_dump_json(),
            finish_reason="MAX_TOKENS",
        )


def test_output_cut_off_at_the_token_limit_is_never_shown_as_complete():
    provider = MaxTokensProvider()
    r = _run(provider, max_output_tokens=4096)
    assert r.status == "invalid_output"
    assert "max_output_tokens limit (4096)" in r.generation.error
    assert provider.calls == 1  # not retried: the same limit would cut it off again
    assert "Truncated?" not in r.summary


# ----------------------------------------------------------------------------- review checks
# PR #14 review: only clean, complete reports enter the shared cache; entries are immutable.


def _shared(r):
    r.generation.settings["key_source"] = "shared"
    return r


def _tampered(change):
    """A real pipeline run whose LLM output the validator has to repair."""
    from tests.test_research_pipeline import _faithful

    def responder(system, prompt):
        out = _faithful(system, prompt)
        change(out)
        return out

    return _shared(_searched(MockLLMProvider(responder=responder)))


def _fake_quote(out):
    out.published_evidence[0].excerpts[0].quote = "MYC knockout abolished all globin expression"


def _unretrieved_pmid(out):
    out.summary += " See PMID 99999999."


def _unknown_marker(out):
    out.summary += " Also [E99]."


def _wrong_direction(out):
    out.hypotheses[0].related_predictions = ["-HBZ"]


def test_a_clean_complete_report_is_cacheable():
    from tests.test_research_pipeline import _faithful

    clean = _shared(_searched(MockLLMProvider(responder=_faithful)))
    assert clean.status == "complete" and clean.validation.issues == []
    assert limits.cache_refusal(clean) is None
    assert ReportCache(20, timedelta(hours=24)).put(identity(), clean)


@pytest.mark.parametrize(
    "change", [_fake_quote, _unretrieved_pmid, _unknown_marker, _wrong_direction]
)
def test_reports_the_validator_had_to_repair_are_never_cached(change):
    repaired = _tampered(change)
    assert repaired.validation.issues  # the validator caught it
    assert limits.cache_refusal(repaired) is not None
    cache = ReportCache(20, timedelta(hours=24))
    assert not cache.put(identity(), repaired) and len(cache) == 0


def test_incomplete_reports_are_never_cached():
    cut_off = _shared(_searched(MaxTokensProvider(), max_output_tokens=4096))
    assert cut_off.status == "invalid_output"
    errored = report()
    errored.generation.error = "something went wrong"
    unverified = report()
    unverified.validation.excerpts_checked = 2
    unverified.validation.excerpts_verified = 1
    dropped = report()
    dropped.validation.items_dropped = 1
    no_generation = report()
    no_generation.generation = None
    cache = ReportCache(20, timedelta(hours=24))
    for i, bad in enumerate([cut_off, errored, unverified, dropped, no_generation]):
        assert limits.cache_refusal(bad) is not None
        assert not cache.put(identity(question_id=f"q{i}"), bad)
    assert len(cache) == 0


def test_entries_are_immutable_whatever_any_session_does():
    cache = ReportCache(20, timedelta(hours=24))
    original = report()
    reference = original.model_dump()
    cache.put(identity(), original)
    original.summary = "changed by the generating session after caching"
    original.validation.issues.append(
        ValidationIssue(kind="x", location="y", detail="z", action="flagged")
    )
    a, _ = cache.get(identity())
    a.summary = "changed by visitor A"
    a.limitations.append("added by visitor A")
    a.provenance.file_sha256["x"] = "y"
    b, _ = cache.get(identity())
    assert b.model_dump() == reference and b is not a
    with pytest.raises(dataclasses.FrozenInstanceError):  # the entry cannot be reassigned
        cache._items[identity().digest()].blob = "{}"


def test_a_changed_entry_is_detected_rather_than_served():
    cache = ReportCache(20, timedelta(hours=24))
    cache.put(identity(), report())
    key = identity().digest()
    entry = cache._items[key]
    object.__setattr__(entry, "blob", entry.blob.replace("Cached summary.", "Altered."))
    with pytest.raises(RuntimeError, match="changed after it was stored"):
        cache.get(identity())


def test_concurrent_readers_get_independent_copies():
    cache = ReportCache(20, timedelta(hours=24))
    cache.put(identity(), report())

    def read_and_scribble():
        r, _ = cache.get(identity())
        r.summary = f"scribbled {threading.get_ident()}"
        return r

    copies = hammer(16, read_and_scribble)
    assert len({id(c) for c in copies}) == 16
    assert cache.get(identity())[0].summary == "Cached summary."


@pytest.mark.parametrize(
    "shared_off,all_off,reason",
    [(True, False, "kill_switch"), (False, True, "all_disabled"), (True, True, "all_disabled")],
)
def test_the_shared_guard_honours_both_switches_before_the_budget(shared_off, all_off, reason):
    h = Hosting(LimitsConfig())
    guard = h.shared_attempt_guard(lambda: shared_off, lambda: all_off)
    with pytest.raises(HostingLimit) as e:
        guard()
    assert e.value.reason == reason and h.budget.used == 0


def test_the_personal_guard_honours_only_the_all_generation_switch():
    h = Hosting(LimitsConfig())
    h.personal_attempt_guard(lambda: False)()  # nothing raised, nothing charged
    with pytest.raises(HostingLimit) as e:
        h.personal_attempt_guard(lambda: True)()
    assert e.value.reason == "all_disabled" and h.budget.used == 0


def test_the_two_switches_are_independent_settings():
    env = {limits.ENV_DISABLE_ALL: "1"}
    assert limits.switch_on(limits.ENV_DISABLE_ALL, env)
    assert not limits.switch_on(limits.ENV_DISABLE_SHARED, env)
    assert limits.ENV_DISABLE_SHARED != limits.ENV_DISABLE_ALL


# ----------------------------------------------------------------------------- coverage


def _with_coverage(coverage, incomplete=()):
    r = report()
    r.retrieval.literature_coverage = coverage
    r.retrieval.incomplete_queries = list(incomplete)
    return r


@pytest.mark.parametrize(
    "coverage, why",
    [
        ("incomplete", "literature retrieval incomplete"),
        ("not_searched", "literature retrieval not_searched"),
        (None, "literature retrieval not recorded"),
    ],
)
def test_reports_without_complete_literature_retrieval_are_never_cached(coverage, why):
    bad = _with_coverage(coverage, ["MYC AND K562"] if coverage == "incomplete" else ())
    assert bad.status == "complete" and not bad.validation.issues and not bad.generation.error
    assert limits.cache_refusal(bad) == why
    cache = ReportCache(20, timedelta(hours=24))
    assert not cache.put(identity(), bad) and len(cache) == 0


def test_a_real_run_with_a_failed_query_is_refused():
    import requests

    from tests.test_research_pipeline import PAPERS, _faithful

    def search(query, max_results=25):
        if "knockdown" in query:
            raise requests.ReadTimeout("Read timed out. (read timeout=30.0)")
        return PAPERS

    r = _shared(_run(MockLLMProvider(responder=_faithful), fetch=True, search_fn=search))
    assert r.status == "complete" and r.validation.issues == []  # otherwise cacheable
    assert r.retrieval.literature_coverage == "incomplete"
    assert limits.cache_refusal(r) == "literature retrieval incomplete"


def test_entries_from_the_previous_cache_version_are_not_served():
    cache = ReportCache(20, timedelta(hours=24))
    old = identity(cache_version="1")
    assert cache.put(old, report())
    assert limits.CACHE_VERSION == "4"
    assert cache.get(identity(cache_version=limits.CACHE_VERSION)) is None
    assert old.digest() != identity(cache_version=limits.CACHE_VERSION).digest()


def test_the_two_ranking_strategies_do_not_share_a_cache_entry():
    """Phase 5A: the same question under two strategies retrieves different evidence, so a
    report cached under one must never be served for the other."""
    from src.pipelines.research_pipeline import PipelineConfig

    def identity_for(strategy: str):
        return limits.cache_identity(
            question=SUGGESTIONS[0][1],
            settings=SHARED,
            suggestions=SUGGESTIONS,
            provenance=PROVENANCE,
            prompt_version="v",
            prompt_sha256="h",
            pipeline_config=PipelineConfig(ranking_strategy=strategy),
            embedding_model="e",
            index_version="i",
            gemini_model="g",
        )

    new = identity_for("question_context")
    released = identity_for("released_v0_1_4")
    assert new is not None and released is not None
    assert new.digest() != released.digest()
