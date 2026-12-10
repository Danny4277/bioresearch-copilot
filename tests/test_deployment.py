# ruff: noqa: F811  (the google fixture is imported from test_personal_key)
"""Step 6, deployment testing support: real progress events, resource metrics with no
content in them, and no per-report state kept between reports. Offline."""

import gc
import logging
import weakref

import pytest

from app import diagnostics, hosting_mode, resources
from src.models.llm import MockLLMProvider
from src.pipelines.schemas import empty_llm_report
from tests.test_app import generate_button, question_box
from tests.test_personal_key import (  # noqa: F401  (google is a fixture)
    KEY_A,
    SHARED_KEY,
    body,
    enter_key,
    google,
    session,
)
from tests.test_research_pipeline import _faithful, _run

QUESTION = "Does MYC knockdown change erythroid genes? SECRET-QUESTION-MARKER"


def ask(at, question=QUESTION):
    question_box(at).set_value(question)
    generate_button(at).click().run()
    assert not at.exception


@pytest.fixture
def metrics():
    lines: list[str] = []

    class Grab(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())

    handler = Grab()
    diagnostics.log.addHandler(handler)
    yield lines
    diagnostics.log.removeHandler(handler)


# ----------------------------------------------------------------------------- events


def test_the_pipeline_reports_what_actually_happens():
    seen = []

    def search(query, max_results=25):
        from tests.test_research_pipeline import PAPERS

        return PAPERS

    report = _run(
        MockLLMProvider(responder=_faithful),
        fetch=True,
        search_fn=search,
        events=lambda kind, info: seen.append((kind, info)),
    )
    kinds = [k for k, _ in seen]
    queries = len(report.retrieval.europe_pmc_queries)
    assert kinds.count("search") == queries
    assert [i["query_no"] for k, i in seen if k == "search"] == list(range(1, queries + 1))
    assert "embedding" in kinds  # the first query added new papers
    assert kinds[-3:] == ["ranking", "generating", "validating"]
    ranking = next(i for k, i in seen if k == "ranking")
    assert ranking["papers"] == report.retrieval.index_size
    assert next(i for k, i in seen if k == "validating")["evidence"] == len(report.evidence)


def test_a_failing_event_callback_never_changes_the_report():
    def broken(kind, info):
        raise RuntimeError("UI went away")

    quiet = _run(MockLLMProvider([empty_llm_report("s", "l")]))
    noisy = _run(MockLLMProvider([empty_llm_report("s", "l")]), events=broken)
    a, b = quiet.model_dump(), noisy.model_dump()
    a.pop("created_at"), b.pop("created_at")
    a["generation"].pop("latency_s"), b["generation"].pop("latency_s")
    assert a == b


def test_every_event_has_a_label():
    from app import view_models as vm

    assert vm.event_label("search", {"query_no": 2, "queries": 4}).startswith(
        "Searching Europe PMC: query 2 of 4"
    )
    assert "Embedding 25 abstracts" in vm.event_label(
        "embedding", {"query_no": 1, "queries": 4, "papers": 25}
    )
    assert "Ranking 97 papers" in vm.event_label("ranking", {"papers": 97, "texts": 6})
    assert vm.event_label("gemini_request", {"request": 2}) == "Waiting for Gemini (request 2)…"
    assert vm.event_label("generating", {"attempt": 1}) is None  # the request line says it
    assert "12 papers" in vm.event_label("validating", {"evidence": 12})


# ----------------------------------------------------------------------------- the app


def status_lines(at):
    return [m.value for m in at.markdown]


def test_the_status_shows_real_stages_and_metrics_carry_no_content(google, metrics):
    at = session("personal")
    enter_key(at, KEY_A)
    ask(at)
    lines = status_lines(at)
    assert any(line.startswith("Searching Europe PMC: query 1 of 4") for line in lines)
    assert any(line.startswith("Embedding 5 abstracts from query 1") for line in lines)
    assert any(line.startswith("Ranking 5 papers") for line in lines)
    assert "Waiting for Gemini…" in lines
    assert any(line.startswith("Checking citations") for line in lines)

    joined = "\n".join(metrics)
    assert "event=report_start" in joined and "key_source=personal" in joined
    for stage in ("search", "embedding", "ranking", "gemini", "validating"):
        assert f"stage={stage} " in joined
    assert "event=report report=" in joined and "status=complete" in joined
    for secret in ("SECRET-QUESTION-MARKER", KEY_A, SHARED_KEY, "erythroid"):
        assert secret not in joined


def test_retries_show_as_numbered_gemini_requests(google, metrics):
    google.answer(SHARED_KEY, 503, body("synthetic", "503-unavailable.json"))
    at = session("live")
    ask(at)
    lines = status_lines(at)
    assert "Waiting for Gemini…" in lines and "Waiting for Gemini (request 3)…" in lines
    assert "status=llm_error" in "\n".join(metrics)
    sent = len(google.requests)  # the provider's own retry policy decides how many
    assert sent >= 3 and f"gemini_requests={sent} " in "\n".join(metrics)


def test_a_refused_attempt_is_not_counted_as_a_gemini_request(google, monkeypatch, metrics):
    from app import limits

    monkeypatch.setenv(limits.ENV_SHARED_DAILY, "1")
    google.answer(SHARED_KEY, 503, body("synthetic", "503-unavailable.json"))
    at = session("live")
    ask(at)  # the page reruns to show the budget notice, so read the metrics line
    assert google.requests == [SHARED_KEY]
    report_line = next(line for line in metrics if "event=report " in line)
    assert "gemini_requests=1 " in report_line  # the retry was refused, not sent


def test_the_startup_line_is_logged_once_per_process(google, metrics):
    resources.started.clear()
    session("example")
    session("example")
    assert sum("event=startup" in line for line in metrics) == 1


def test_the_diagnostics_panel_is_off_unless_switched_on(google, monkeypatch):
    at = session("live")
    assert not any("Diagnostics" in e.label for e in at.expander)
    monkeypatch.setenv(diagnostics.ENV_DIAGNOSTICS, "1")
    at = session("live")
    ask(at)
    at.run()
    assert any("Diagnostics" in e.label for e in at.expander)
    shown = str([j.value for j in at.json])
    assert "rss_mb" in shown and "SECRET-QUESTION-MARKER" not in shown


def test_nothing_from_a_report_is_kept_after_it(google, monkeypatch):
    """Consecutive reports: each runtime index (and its embeddings) is freed afterwards, so
    memory does not grow report by report."""
    stores = []
    real = hosting_mode.runtime_store

    def tracked(embedder):
        store = real(embedder)
        stores.append(weakref.ref(store))
        return store

    monkeypatch.setattr(hosting_mode, "runtime_store", tracked)
    at = session("live")
    for n in range(3):
        ask(at, f"Question number {n} about MYC and erythroid genes?")
        gc.collect()
        assert len(stores) == n + 1
        assert all(ref() is None for ref in stores), "a runtime index outlived its report"


def test_snapshot_reads_what_the_platform_exposes():
    snap = diagnostics.snapshot()
    assert snap["peak_rss_mb"] > 0 and snap["cpu_s"] >= 0 and snap["uptime_s"] >= 0
    assert set(snap) >= {"rss_mb", "memory_limit_mb", "cpu_quota_cores", "cpus_visible"}
