"""Runtime literature retrieval on a local install (v0.1.1 local-first release).

A local install reuses the hosted app's per-report Europe PMC search and in-memory index
(``hosting_mode.bounded_search`` and ``runtime_store``) without becoming a hosted app: no
terms step, no shared-key budget or wording, no report cache, nothing written to disk.
Every test here is offline: Europe PMC is replaced by a recorder and every socket is
refused.
"""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

from app import hosting_mode
from src.retrieval import europe_pmc
from tests.test_app import generate_button, question_box, widget
from tests.test_personal_key import fixture_papers

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")


# ----------------------------------------------------------------------------- the choice


@pytest.mark.parametrize(
    "env, present, configured, expected",
    [
        ({}, False, False, "runtime"),  # a new install: no index anywhere
        ({}, True, False, "index"),  # an install that built one keeps using it
        ({}, False, True, "index"),  # BIOCOPILOT_INDEX names one
        ({"BIOCOPILOT_RETRIEVAL": "runtime"}, True, True, "runtime"),
        ({"BIOCOPILOT_RETRIEVAL": "index"}, False, False, "index"),
        ({"BIOCOPILOT_RETRIEVAL": "AUTO"}, False, False, "runtime"),
        ({"BIOCOPILOT_RETRIEVAL": "nonsense"}, True, False, "index"),  # treated as auto
    ],
)
def test_local_retrieval_choice(env, present, configured, expected):
    got = hosting_mode.retrieval_mode(
        env, hosted=False, index_present=present, index_configured=configured
    )
    assert got == expected


@pytest.mark.parametrize("choice", ["auto", "runtime", "index"])
def test_hosted_is_always_runtime(choice):
    env = {"BIOCOPILOT_RETRIEVAL": choice}
    assert (
        hosting_mode.retrieval_mode(env, hosted=True, index_present=True, index_configured=True)
        == "runtime"
    )


def test_the_choice_can_come_from_streamlit_secrets():
    secrets = {"BIOCOPILOT_RETRIEVAL": "runtime"}
    assert hosting_mode.retrieval_choice({}, secrets) == "runtime"
    assert hosting_mode.retrieval_choice({"BIOCOPILOT_RETRIEVAL": "index"}, secrets) == "index"


# ----------------------------------------------------------------------------- live status


@pytest.fixture
def local_runtime(monkeypatch, tmp_path):
    """A local install with no index, runtime retrieval, the mock LLM, the offline hashing
    embedder, a recording stand-in for Europe PMC and every socket refused."""

    def refuse(*args, **kwargs):
        raise AssertionError(f"a test tried to open a real network connection: {args!r}")

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)

    calls = []

    def search(query, max_results=25, **kwargs):
        calls.append({"query": query, "max_results": max_results, **kwargs})
        return fixture_papers()

    monkeypatch.setattr(europe_pmc, "search", search)
    for name in ("BIOCOPILOT_HOSTED", "GEMINI_API_KEY", "GOOGLE_API_KEY", "HF_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "mock")
    monkeypatch.setenv("BIOCOPILOT_RETRIEVAL", "runtime")
    monkeypatch.setenv("BIOCOPILOT_EMBEDDING_MODEL", "hashing-256")
    index = tmp_path / "index"  # named, so it must stay untouched
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(index))
    return calls, index


def test_runtime_needs_no_index(local_runtime):
    from app import resources

    status = resources.live_status()
    assert status.retrieval == "runtime" and status.runtime and not status.hosted
    assert status.index_present
    assert status.index_model == "hashing-256"
    assert not any("index" in p.lower() for p in status.problems)


def test_index_retrieval_without_an_index_says_how_to_fix_it(monkeypatch, tmp_path):
    from app import resources

    monkeypatch.delenv("BIOCOPILOT_HOSTED", raising=False)
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "mock")
    monkeypatch.setenv("BIOCOPILOT_RETRIEVAL", "index")
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(tmp_path / "missing"))
    status = resources.live_status()
    assert status.retrieval == "index" and not status.runtime
    assert any("No literature index" in p for p in status.problems)


def test_a_missing_package_is_explained_for_a_local_install():
    from app.resources import LiveStatus

    status = LiveStatus(
        provider="mock",
        model="mock",
        key_present=False,
        index_path=Path("data/index"),
        index_present=True,
        index_model="google/embeddinggemma-300m",
        index_size=0,
        embeddings_installed=False,
        sdk_installed=True,
        retrieval="runtime",
    )
    problems = " ".join(status.problems)
    assert 'pip install -e ".[embeddings]"' in problems
    assert "hosted" not in problems


def test_a_local_hugging_face_refusal_names_the_local_fix():
    class GatedRepoError(Exception):
        pass

    local = hosting_mode.resource_problem(GatedRepoError("401"), "m", hosted=False)
    assert "hf auth login" in local and "doctor.py" in local
    assert "administrator" not in local
    hosted = hosting_mode.resource_problem(GatedRepoError("401"), "m")
    assert "administrator" in hosted


# ----------------------------------------------------------------------------- the app


def test_a_local_runtime_report_reuses_the_hosted_retrieval_and_nothing_hosted(
    local_runtime,
):
    from streamlit.testing.v1 import AppTest

    from app import resources

    calls, index = local_runtime
    budget_before = resources.hosting().budget.used
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["mode"] = "live"
    at.run()
    assert not at.exception
    text = " ".join(c.value for c in at.sidebar.caption)
    assert "built for each report from Europe PMC" in text
    assert "Shared key today" not in text  # no hosted budget wording
    # Search is forced on and saving off, as on the hosted app.
    assert widget(at, "toggle", "fetch").disabled
    assert widget(at, "toggle", "save").disabled
    assert not [c for c in at.checkbox if c.key == "terms_box"]  # no hosted terms step

    question_box(at).set_value("Does MYC knockdown change erythroid genes?")
    generate_button(at, accept_terms=False).click().run()
    assert not at.exception
    assert at.session_state.generation_count == 1
    report = next(iter(at.session_state.reports.values()))

    # The hosted bounds, applied to every query the pipeline planned.
    bounds = hosting_mode.HOSTED_BOUNDS
    assert len(calls) == len(report.retrieval.europe_pmc_queries) == 4
    assert {c["query"] for c in calls} == set(report.retrieval.europe_pmc_queries)
    for c in calls:
        assert c["max_results"] <= bounds.max_results_per_query
        assert c["timeout"] == bounds.timeout_s
        assert c["retries"] == bounds.retries
        assert c["max_pages"] == bounds.max_pages
        assert c["retry_timeouts"] is True and c["deadline"] is not None
    assert report.retrieval.literature_coverage == "complete"
    assert report.retrieval.index_model_id == "hashing-256"
    assert report.retrieval.index_size == 5
    assert report.generation.prompt_version == "research-report-v2"
    assert report.generation.settings["key_source"] == "local_environment"
    assert report.validation is not None

    # Nothing hosted happened, and nothing was written. The app's own request counter
    # moves exactly as it does for an index install (one mock request); see
    # test_runtime_and_index_retrieval_count_requests_alike.
    assert resources.hosting().budget.used == budget_before + 1
    assert len(resources.hosting().cache) == 0
    assert not index.exists()


def test_a_local_index_install_is_unchanged(monkeypatch, tmp_path):
    """auto with an index: the index on disk, search optional, as before this release."""
    from streamlit.testing.v1 import AppTest

    from app import resources
    from tests.test_personal_key import _index

    monkeypatch.delenv("BIOCOPILOT_HOSTED", raising=False)
    monkeypatch.delenv("BIOCOPILOT_RETRIEVAL", raising=False)
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "mock")
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(_index(tmp_path)))
    assert resources.live_status().retrieval == "index"
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["mode"] = "live"
    at.run()
    assert not at.exception
    assert not widget(at, "toggle", "fetch").disabled
    assert any("Index: 5 papers" in c.value for c in at.sidebar.caption)


def _one_report(at):
    question_box(at).set_value("Does MYC knockdown change erythroid genes?")
    generate_button(at, accept_terms=False).click().run()
    assert not at.exception and at.session_state.generation_count == 1


def test_runtime_and_index_retrieval_count_requests_alike(local_runtime, monkeypatch, tmp_path):
    """Retrieval is the only difference: the app's limits behave the same either way."""
    from streamlit.testing.v1 import AppTest

    from app import resources
    from tests.test_personal_key import _index

    used = {}
    for mode in ("runtime", "index"):
        resources.hosting.clear()
        monkeypatch.setenv("BIOCOPILOT_RETRIEVAL", mode)
        if mode == "index":
            monkeypatch.setenv("BIOCOPILOT_INDEX", str(_index(tmp_path)))
        at = AppTest.from_file(APP, default_timeout=60)
        at.query_params["mode"] = "live"
        at.run()
        if mode == "index":
            widget(at, "toggle", "fetch").set_value(False).run()
        _one_report(at)
        used[mode] = (resources.hosting().budget.used, len(resources.hosting().cache))
    assert used["runtime"] == used["index"] == (1, 0)


# ----------------------------------------------------------------------------- the CLI


def test_cli_runtime_report(local_runtime, tmp_path, capsys):
    from scripts import research_report

    calls, index = local_runtime
    out = tmp_path / "reports"
    code = research_report.main(["--provider", "mock", "--out", str(out)])
    printed = capsys.readouterr().out
    assert code == 0, printed
    assert "retrieval: runtime" in printed
    assert len(calls) == 4
    assert all(c["max_results"] <= 25 and c["timeout"] == 30.0 for c in calls)
    assert len(list(out.glob("report_*.json"))) == 1
    assert not index.exists()


def test_cli_refuses_impossible_combinations(local_runtime, tmp_path, capsys):
    from scripts import research_report

    calls, _ = local_runtime
    assert research_report.main(["--provider", "mock", "--no-fetch"]) == 2
    assert "--no-fetch" in capsys.readouterr().err
    missing = str(tmp_path / "nothing")
    assert (
        research_report.main(["--provider", "mock", "--retrieval", "index", "--index", missing])
        == 2
    )
    assert "--retrieval runtime" in capsys.readouterr().err
    assert calls == []


def test_cli_ignores_hosted_mode(local_runtime, monkeypatch, capsys, tmp_path):
    """The CLI is always a local run: BIOCOPILOT_HOSTED does not force runtime retrieval."""
    from scripts import research_report

    monkeypatch.setenv("BIOCOPILOT_HOSTED", "1")
    monkeypatch.setenv("BIOCOPILOT_RETRIEVAL", "index")
    missing = str(tmp_path / "nothing")
    assert research_report.main(["--provider", "mock", "--index", missing]) == 2


# ----------------------------------------------------------------------------- Windows


def test_metrics_work_without_the_unix_resource_module(monkeypatch):
    """Windows has no ``resource`` module: the app must still import and measure."""
    from app import diagnostics

    monkeypatch.setattr(diagnostics, "resource", None)
    assert isinstance(diagnostics.peak_rss_mb(), float)
    assert diagnostics.cpu_seconds() >= 0
    assert "peak_rss_mb" in diagnostics.snapshot()
