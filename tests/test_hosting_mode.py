# ruff: noqa: F811  (the google fixture is imported from test_personal_key)
"""Step 5, hosted mode: settings enforced on the server, secrets, bounded runtime retrieval,
resource failures, and an example mode that loads nothing. Offline throughout."""

import json
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from app import hosting_mode, resources
from app.hosting_mode import RetrievalBounds, bounded_search, enforce_settings, setting
from src.retrieval import europe_pmc
from tests.test_app import APP, generate_button, widget
from tests.test_personal_key import (  # noqa: F401  (google is a fixture)
    SHARED_KEY,
    google,
    page_text,
    session,
    state_dump,
)

REPO = Path(__file__).resolve().parents[1]
HF_TOKEN = "hf_FABRICATEDfabricatedFABRICATEDfabri"


def ask(at, question="Does MYC knockdown change erythroid genes?"):
    from tests.test_app import question_box

    question_box(at).set_value(question)
    generate_button(at).click().run()
    assert not at.exception


def report_of(at, mode="live"):
    return at.session_state.reports[at.session_state.current[mode]]


# ----------------------------------------------------------------------------- settings


class NoSecrets:
    def get(self, name):
        raise FileNotFoundError("no secrets.toml")


def test_settings_come_from_the_environment_then_top_level_secrets():
    assert setting("X", {"X": " a "}, {"X": "b"}) == "a"
    assert setting("X", {}, {"X": "b"}) == "b"
    assert setting("X", {"X": ""}, {"X": "b"}) == "b"
    assert setting("X", {}, NoSecrets()) is None
    assert setting("X", {}, None) is None
    assert setting("X", {}, {"X": {"nested": "table"}}) is None  # only top-level values


@pytest.mark.parametrize("value,on", [("1", True), ("true", True), ("0", False), ("", False)])
def test_hosted_mode_from_the_environment_or_secrets(value, on):
    assert hosting_mode.is_hosted({hosting_mode.ENV_HOSTED: value}) is on
    assert hosting_mode.is_hosted({}, {hosting_mode.ENV_HOSTED: value}) is on


@pytest.mark.parametrize(
    "requested",
    [
        {"k": 12, "fetch": False, "save": True},
        {"k": 99, "fetch": True, "save": True},
        {"k": -5, "fetch": "", "save": "yes"},
        {"k": "lots"},
    ],
)
def test_hosted_settings_are_forced_whatever_is_requested(requested):
    out = enforce_settings(requested, hosted=True)
    assert out["fetch"] is True and out["save"] is False
    assert hosting_mode.K_MIN <= out["k"] <= hosting_mode.K_MAX


def test_local_settings_are_kept_within_range_and_saving_needs_search():
    assert enforce_settings({"k": 8, "fetch": False, "save": True}, hosted=False) == {
        "k": 8,
        "fetch": False,
        "save": False,
    }
    assert enforce_settings({"k": 8, "fetch": True, "save": True}, hosted=False)["save"]
    assert enforce_settings({"k": 50, "fetch": True}, hosted=False)["k"] == 20


# ----------------------------------------------------------------------------- retrieval


class FakeSession:
    """Europe PMC pages, each with results lacking abstracts, and endless cursors."""

    def __init__(self):
        self.headers = {}
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append((params["cursorMark"], timeout))
        n = len(self.calls)

        class R:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "resultList": {
                        "result": [{"id": f"{n}-{i}", "source": "MED"} for i in range(5)]
                    },
                    "nextCursorMark": f"c{n}",
                }

        return R()

    def close(self):
        pass


def test_search_paging_is_capped():
    s = FakeSession()
    assert europe_pmc.search("q", max_results=25, session=s, max_pages=2) == []
    assert len(s.calls) == 2
    s = FakeSession()
    europe_pmc.search("q", max_results=25, session=s, max_pages=7)
    assert len(s.calls) == 7


def test_bounded_search_passes_the_hosted_bounds(monkeypatch):
    seen = {}

    def fake(query, **kwargs):
        seen.update(kwargs)
        return []

    monkeypatch.setattr(europe_pmc, "search", fake)
    bounded_search(RetrievalBounds(), clock=lambda: 100.0)("MYC", max_results=100)
    clock = seen.pop("clock")
    assert seen == {
        "max_results": 25,
        "timeout": 30.0,
        "retries": 1,
        "max_pages": 2,
        "retry_timeouts": True,
        "deadline": 250.0,  # 150 s of search time from the start of this query
    }
    assert clock() == 100.0


def test_the_search_budget_counts_search_time_only(monkeypatch):
    """The budget is spent inside searches; time embedding between queries is free."""
    now = [0.0]
    calls = []

    def slow(query, **kwargs):
        calls.append((query, kwargs["deadline"] - now[0]))
        now[0] += 50.0  # this query took 50 s
        return []

    monkeypatch.setattr(europe_pmc, "search", slow)
    search = bounded_search(RetrievalBounds(deadline_s=150), clock=lambda: now[0])
    search("q1")
    now[0] += 30.0  # embedding: not counted
    search("q2")
    search("q3")  # 50 s left of the budget
    with pytest.raises(europe_pmc.DeadlineReached):
        search("q4")
    assert [round(c[1]) for c in calls] == [150, 100, 50]


class ScriptedSession:
    """Stands in for requests.Session: each entry is a response dict, an int (an HTTP
    status), or an exception to raise. Advances a fake clock per request."""

    def __init__(self, script, now, per_request=1.0):
        self.script = list(script)
        self.now = now
        self.per_request = per_request
        self.timeouts = []
        self.headers = {}

    def get(self, url, params=None, timeout=None):
        self.timeouts.append(timeout)
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            self.now[0] += timeout
            raise step
        self.now[0] += self.per_request
        status, payload = (step, {}) if isinstance(step, int) else (200, step)
        return SimpleNamespace(
            status_code=status,
            json=lambda: payload,
            raise_for_status=lambda: (
                (_ for _ in ()).throw(requests.HTTPError(str(status))) if status >= 400 else None
            ),
        )

    def close(self):
        pass


def _page(ids, cursor):
    return {
        "resultList": {
            "result": [
                {"id": str(i), "source": "MED", "title": f"t{i}", "abstractText": f"a{i}"}
                for i in ids
            ]
        },
        "nextCursorMark": cursor,
    }


def test_a_timed_out_request_is_retried_once(monkeypatch):
    now = [0.0]
    session = ScriptedSession([requests.ReadTimeout("slow"), _page(range(25), None)], now)
    papers = europe_pmc.search(
        "q", session=session, timeout=30, retries=1, retry_timeouts=True, clock=lambda: now[0]
    )
    assert len(papers) == 25 and session.timeouts == [30, 30]


def test_a_second_timeout_fails_the_query():
    now = [0.0]
    session = ScriptedSession([requests.ReadTimeout("slow"), requests.ReadTimeout("slow")], now)
    with pytest.raises(requests.Timeout):
        europe_pmc.search(
            "q", session=session, timeout=30, retries=1, retry_timeouts=True, clock=lambda: now[0]
        )
    assert len(session.timeouts) == 2


def test_without_timeout_retries_local_search_behaves_as_before():
    now = [0.0]
    session = ScriptedSession([requests.ReadTimeout("slow")], now)
    with pytest.raises(requests.Timeout):
        europe_pmc.search("q", session=session, timeout=30, retries=3, clock=lambda: now[0])
    assert len(session.timeouts) == 1


def test_the_deadline_bounds_every_request_retry_and_page():
    now = [0.0]
    session = ScriptedSession(
        [requests.ReadTimeout("slow"), requests.ReadTimeout("slow")], now, per_request=1.0
    )
    with pytest.raises(requests.Timeout):
        europe_pmc.search(
            "q",
            session=session,
            timeout=30,
            retries=1,
            retry_timeouts=True,
            deadline=40.0,
            clock=lambda: now[0],
        )
    assert session.timeouts == [30, 10]  # the retry gets only what is left
    assert now[0] == 40.0


def test_no_request_starts_after_the_deadline():
    now = [0.0]
    session = ScriptedSession([requests.ReadTimeout("slow")], now)
    with pytest.raises(europe_pmc.DeadlineReached):
        europe_pmc.search(
            "q",
            session=session,
            timeout=30,
            retries=1,
            retry_timeouts=True,
            deadline=30.0,
            clock=lambda: now[0],
        )
    assert session.timeouts == [30]  # the retry was not started at t=30


def test_a_backoff_wait_is_not_started_past_the_deadline():
    now = [0.0]
    session = ScriptedSession([503], now, per_request=29.5)
    with pytest.raises(europe_pmc.DeadlineReached):
        europe_pmc.search(
            "q",
            session=session,
            timeout=30,
            retries=1,
            backoff=1.0,
            deadline=30.0,
            clock=lambda: now[0],
        )


def test_pages_that_arrived_are_kept_when_a_later_page_fails():
    now = [0.0]
    page1 = _page(range(20), "next")  # 20 of 25 wanted: a second page is needed
    session = ScriptedSession([page1, requests.ReadTimeout("slow"), requests.ReadTimeout("x")], now)
    with pytest.raises(europe_pmc.SearchIncomplete) as e:
        europe_pmc.search(
            "q",
            session=session,
            timeout=30,
            retries=1,
            retry_timeouts=True,
            max_pages=2,
            clock=lambda: now[0],
        )
    assert len(e.value.papers) == 20


def _coverage_run(search_fn):
    from src.models.llm import MockLLMProvider
    from src.pipelines.schemas import empty_llm_report
    from tests.test_research_pipeline import _run

    return _run(MockLLMProvider([empty_llm_report("x", "y")]), fetch=True, search_fn=search_fn)


def test_complete_retrieval_is_recorded():
    from tests.test_research_pipeline import PAPERS

    report = _coverage_run(lambda q, max_results=25: PAPERS)
    r = report.retrieval
    assert r.literature_coverage == "complete" and r.incomplete_queries == [] and not r.errors
    assert not any("coverage is incomplete" in t for t in report.automatic_limitations)


def test_failed_cut_short_and_unrun_queries_make_retrieval_incomplete():
    from tests.test_research_pipeline import PAPERS

    def search(query, max_results=25):
        n = search.calls = getattr(search, "calls", 0) + 1
        if n == 2:
            raise requests.ReadTimeout("slow")
        if n == 3:
            raise europe_pmc.SearchIncomplete("stopped after 2 papers", PAPERS[:2])
        if n == 4:
            raise europe_pmc.DeadlineReached("search time budget of 150 s used up")
        return PAPERS

    report = _coverage_run(search)
    r = report.retrieval
    queries = r.europe_pmc_queries
    assert r.literature_coverage == "incomplete"
    assert r.incomplete_queries == queries[1:4]
    assert r.fetched[queries[2]] == 2  # the pages that arrived were kept
    assert any("cut short" in e for e in r.errors) and any("not run" in e for e in r.errors)
    assert any(
        t.startswith("Literature coverage is incomplete: 3 of 4")
        for t in report.automatic_limitations
    )


def test_a_used_up_budget_is_recorded_in_the_report_not_raised(monkeypatch):
    monkeypatch.setattr(europe_pmc, "search", lambda q, **k: [])
    report = _coverage_run(bounded_search(RetrievalBounds(deadline_s=0)))
    r = report.retrieval
    assert r.literature_coverage == "incomplete"
    assert r.errors and all("not run" in e for e in r.errors)


def test_coverage_is_in_both_exports():
    from src.pipelines.render import render_markdown

    report = _coverage_run(lambda q, max_results=25: (_ for _ in ()).throw(requests.Timeout()))
    assert json.loads(report.model_dump_json())["retrieval"]["literature_coverage"] == "incomplete"
    md = render_markdown(report)
    assert "Literature coverage: **incomplete**" in md


def test_reports_from_before_coverage_was_recorded_still_load():
    from src.pipelines.examples import load_example
    from src.pipelines.render import coverage_warning

    example = load_example().report
    assert example.retrieval.literature_coverage is None
    assert coverage_warning(example.retrieval) is None


def test_the_runtime_store_is_empty_and_matches_the_embedder():
    from src.models.embeddings import HashingEmbedder

    store = hosting_mode.runtime_store(HashingEmbedder(64))
    assert len(store) == 0 and store.dim == 64 and store.model_id == "hashing-64"


# ----------------------------------------------------------------------------- errors


class GatedRepoError(OSError):
    pass


class LocalEntryNotFoundError(OSError):
    pass


@pytest.mark.parametrize(
    "error,expected",
    [
        (
            GatedRepoError(f"401 Client Error. Access to model is restricted. token={HF_TOKEN}"),
            "refused access",
        ),
        (
            OSError("You are trying to access a gated repo. Make sure to have access"),
            "refused access",
        ),
        (LocalEntryNotFoundError("Cannot reach the Hub, offline"), "network problem"),
        (MemoryError(), "ran out of memory"),
        (ModuleNotFoundError("No module named 'sentence_transformers'"), "package"),
        (RuntimeError(f"weird failure with {HF_TOKEN} and {SHARED_KEY}"), "RuntimeError"),
    ],
)
def test_resource_failures_get_clear_messages_without_secrets(error, expected):
    message = hosting_mode.resource_problem(
        error, "google/embeddinggemma-300m", [HF_TOKEN, SHARED_KEY]
    )
    assert expected in message
    assert HF_TOKEN not in message and SHARED_KEY not in message


# ----------------------------------------------------------------------------- the app


def test_hosted_reports_use_a_runtime_index_and_never_touch_disk(google, monkeypatch, tmp_path):
    from src.retrieval.vector_store import VectorStore

    def no_disk(*args, **kwargs):
        raise AssertionError("the hosted app read or wrote an index on disk")

    monkeypatch.setattr(VectorStore, "save", no_disk)
    monkeypatch.setattr(VectorStore, "load", no_disk)
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(tmp_path / "does-not-exist"))
    resources.index.clear()
    at = session("live")
    assert not generate_button(at).disabled  # no index needed
    ask(at)
    report = report_of(at)
    assert report.status == "complete" and google.requests == [SHARED_KEY]
    assert report.retrieval.index_model_id == "hashing-256"
    assert report.retrieval.added_to_index == report.retrieval.index_size == 5
    assert not (tmp_path / "does-not-exist").exists()


def test_advanced_settings_cannot_turn_on_saving_or_turn_off_search(google, monkeypatch):
    from src.retrieval.vector_store import VectorStore

    monkeypatch.setattr(
        VectorStore, "save", lambda *a, **k: (_ for _ in ()).throw(AssertionError("saved"))
    )
    at = session("live")
    assert widget(at, "toggle", "save").disabled and widget(at, "toggle", "fetch").disabled
    # A tampered session: the widget state says save on, search off, k out of range.
    at.session_state["save"] = True
    at.session_state["fetch"] = False
    at.run()
    ask(at)
    report = report_of(at)
    assert report.status == "complete"
    assert report.retrieval.europe_pmc_queries and report.retrieval.fetched  # search ran


@pytest.mark.parametrize(
    "params",
    [
        {"save": "1", "fetch": "0", "k": "99"},
        {"hosted": "0", "BIOCOPILOT_HOSTED": "0"},
        {"BIOCOPILOT_DISABLE_ALL_GENERATION": "0", "key_source": "personal"},
        {"mode": "admin"},
    ],
)
def test_url_parameters_cannot_change_hosted_restrictions(google, params):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["mode"] = "live"
    for name, value in params.items():
        at.query_params[name] = value
    at.run()
    assert not at.exception
    if params.get("mode") == "admin":
        assert at.session_state.mode == "example"  # unknown modes fall back
        return
    assert widget(at, "toggle", "save").disabled
    ask(at)
    report = report_of(at)
    assert report.generation.settings["key_source"] == "shared"
    assert report.retrieval.fetched  # search stayed on


def test_secrets_from_streamlit_secrets_only(google, monkeypatch):
    """No environment variables at all: the hosted flag and key come from st.secrets."""
    from streamlit.testing.v1 import AppTest

    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("BIOCOPILOT_HOSTED")
    at = AppTest.from_file(APP, default_timeout=60)
    at.secrets["BIOCOPILOT_HOSTED"] = "1"
    at.secrets["GEMINI_API_KEY"] = SHARED_KEY
    at.query_params["mode"] = "live"
    at.run()
    assert "shared free-tier key" in page_text(at)
    ask(at)
    assert google.requests == [SHARED_KEY]
    assert SHARED_KEY not in page_text(at) and SHARED_KEY not in state_dump(at)
    assert SHARED_KEY not in json.dumps(report_of(at).model_dump(mode="json"))


def test_missing_secrets_are_explained_and_the_example_still_works(google, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setenv("BIOCOPILOT_EMBEDDING_MODEL", "google/embeddinggemma-300m")
    monkeypatch.delenv("HF_TOKEN", raising=False)
    at = session("live")
    text = " ".join(w.value for w in at.warning)
    assert "No Gemini API key is configured on the server" in text
    import importlib.util

    if importlib.util.find_spec("sentence_transformers") is None:  # CI's lighter install
        assert "sentence-transformers is missing" in text
    else:
        assert "No Hugging Face token is configured" in text
    assert generate_button(at).disabled
    assert google.requests == []
    example = session("example")
    assert [t.label for t in example.tabs][:1] == ["Report"]


def test_an_embedding_model_auth_failure_is_explained_without_the_token(google, monkeypatch):
    monkeypatch.setenv("HF_TOKEN", HF_TOKEN)

    def refuse(model_id):
        raise OSError(
            f"401 Client Error: Unauthorized for url https://huggingface.co/{model_id} "
            f"(token {HF_TOKEN})"
        )

    monkeypatch.setattr(resources, "embedder", refuse)
    at = session("live")
    ask(at)
    text = page_text(at)
    assert "Hugging Face refused access" in text and "HF_TOKEN" in text
    assert HF_TOKEN not in text and HF_TOKEN not in state_dump(at)
    assert google.requests == []  # nothing reached Gemini
    assert resources.hosting().gate.active == 0
    assert at.session_state.shared_reports_used == 1  # counted: it was a real attempt


# ----------------------------------------------------------------------------- lazy loading

HEAVY = ("torch", "sentence_transformers", "transformers", "huggingface_hub", "google.genai")

_PROBE = textwrap.dedent(
    """
    import json, os, socket, sys
    sys.path.insert(0, {repo!r})
    _connect, _create, _resolve = (
        socket.socket.connect, socket.create_connection, socket.getaddrinfo)
    def _local(address):  # loopback is not the network (asyncio on Windows uses it)
        host = address[0] if isinstance(address, tuple) else address
        return isinstance(host, str) and (host.startswith("127.") or host in ("::1", "localhost"))
    def connect(self, address):
        if _local(address):
            return _connect(self, address)
        raise AssertionError("network")
    def create_connection(address, *a, **k):
        if _local(address):
            return _create(address, *a, **k)
        raise AssertionError("network")
    def getaddrinfo(host, *a, **k):
        if _local((host,)):
            return _resolve(host, *a, **k)
        raise AssertionError("network")
    socket.socket.connect = connect
    socket.create_connection = create_connection
    socket.getaddrinfo = getaddrinfo
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "HF_TOKEN"):
        os.environ.pop(name, None)
    os.environ["BIOCOPILOT_HOSTED"] = "1"
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file({app!r}, default_timeout=60)
    at.query_params["mode"] = {mode!r}
    at.run()
    assert not at.exception, at.exception
    print(json.dumps({{
        "loaded": [m for m in {heavy!r} if m in sys.modules],
        "tabs": [t.label for t in at.tabs],
    }}))
    """
)


@pytest.mark.parametrize("mode", ["example", "live", "personal", "local"])
def test_no_page_loads_a_model_a_credential_or_the_network(mode):
    """A fresh interpreter per mode, sockets refused, no keys: opening any page imports no
    model library and no Gemini SDK. EmbeddingGemma loads on the first live report only."""
    code = _PROBE.format(repo=str(REPO), app=APP, mode=mode, heavy=HEAVY)
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=120, cwd=REPO
    )
    assert out.returncode == 0, out.stderr[-2000:]
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["loaded"] == []
    if mode == "example":
        assert result["tabs"] == ["Report", "Publications", "Prediction", "Provenance"]


# ----------------------------------------------------------------------------- the bundle


def _need_git() -> None:
    import shutil

    if shutil.which("git") is None:
        pytest.skip("git is not installed")


def _tracked() -> list[str]:
    _need_git()
    out = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    if out.returncode != 0:
        pytest.skip("not a git checkout")
    return [line for line in out.stdout.splitlines() if (REPO / line).is_file()]


def test_the_bundle_carries_no_index_abstracts_embeddings_weights_or_credentials():
    import re

    files = _tracked()
    assert files
    # data/ holds only folder placeholders: no literature index, papers or vectors.
    assert [f for f in files if f.startswith("data/") and not f.endswith(".gitkeep")] == []
    assert not [f for f in files if f.endswith(("papers.jsonl", "vectors.npy"))]
    # .npy files are the committed CellGemma reference arrays, and only those.
    assert all(f.startswith("benchmarks/gpu_reference/") for f in files if f.endswith(".npy"))
    weights = (".safetensors", ".bin", ".pt", ".pth", ".ckpt", ".gguf", ".onnx", ".h5")
    assert not [f for f in files if f.endswith(weights)]
    assert ".streamlit/secrets.toml" not in files and ".env" not in files
    # No real-looking credential anywhere outside tests (whose keys are fabricated).
    key = re.compile(r"AIza[0-9A-Za-z_-]{35}|hf_[A-Za-z0-9]{30,}")
    leaks = [
        f
        for f in files
        if not f.startswith("tests/")
        and not f.endswith((".png", ".gif", ".mp4", ".npy", ".pdf", ".svg"))
        and key.search((REPO / f).read_text(errors="ignore"))
    ]
    assert leaks == []


def test_the_secrets_file_is_ignored_and_the_template_holds_placeholders_only():
    tomllib = pytest.importorskip("tomllib")  # Python 3.11+

    _need_git()
    out = subprocess.run(
        ["git", "check-ignore", "-q", ".streamlit/secrets.toml"], cwd=REPO, capture_output=True
    )
    assert out.returncode == 0  # ignored
    template = tomllib.loads(
        (REPO / ".streamlit" / "secrets.toml.example").read_text(encoding="utf-8")
    )
    assert set(template) == {"BIOCOPILOT_HOSTED", "GEMINI_API_KEY", "HF_TOKEN"}
    assert template["GEMINI_API_KEY"].startswith("<placeholder")
    assert template["HF_TOKEN"].startswith("<placeholder")
    # The names are the ones the app reads.
    assert hosting_mode.ENV_HOSTED in template and hosting_mode.HF_TOKEN_NAME in template
    assert set(hosting_mode.GEMINI_KEY_NAMES) & set(template)


def test_hosted_dependencies_are_pinned_and_cpu_only():
    lines = [
        line.strip()
        for line in (REPO / "app" / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    options = [line for line in lines if line.startswith("-")]
    packages = [line for line in lines if not line.startswith("-")]
    assert options == ["--find-links https://download.pytorch.org/whl/cpu/torch/"]
    assert all("==" in p for p in packages), packages
    assert "torch==2.15.0+cpu" in packages
    names = {p.split("==")[0].lower() for p in packages}
    assert {"streamlit", "google-genai", "sentence-transformers", "torch"} <= names
    assert not names & {"faiss-gpu", "torch-xla", "jupyter", "scanpy", "anndata"}


# ----------------------------------------------------------------------------- CLI unchanged


def test_the_cli_still_works_offline_and_ignores_hosted_mode(tmp_path):
    """The local CLI reads the index on disk even if BIOCOPILOT_HOSTED is set in the shell."""
    import os

    from tests.test_personal_key import _index

    index = _index(tmp_path)
    out = tmp_path / "reports"
    env = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "HF_TOKEN")}
    env["BIOCOPILOT_HOSTED"] = "1"
    run = subprocess.run(
        [
            sys.executable,
            "scripts/research_report.py",
            "Does MYC knockdown change erythroid genes?",
            "--provider",
            "mock",
            "--no-fetch",
            "--index",
            str(index),
            "--out",
            str(out),
        ],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert run.returncode == 0, run.stderr[-2000:]
    (written,) = out.glob("report_*.json")
    report = json.loads(written.read_text(encoding="utf-8"))
    assert "key_source" not in report["generation"]["settings"]  # mock: no key at all
    assert report["retrieval"]["index_size"] == 5  # the index on disk
    search = subprocess.run(
        [sys.executable, "scripts/literature_index.py", "--index", str(index), "search", "MYC"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert search.returncode == 0, search.stderr[-2000:]
    assert "MYC and K562 study" in search.stdout


# ----------------------------------------------------------------------------- no git


def _need_history() -> None:
    _need_git()
    out = subprocess.run(
        ["git", "rev-parse", "--is-shallow-repository"], cwd=REPO, capture_output=True, text=True
    )
    if out.stdout.strip() != "false":
        pytest.skip("needs a git clone with full history")


def test_the_reference_manifest_matches_git():
    _need_history()
    from scripts.write_reference_manifest import build

    from src.pipelines.perturbation import REFERENCE_MANIFEST

    assert json.loads(REFERENCE_MANIFEST.read_text(encoding="utf-8")) == build(), (
        "run python scripts/write_reference_manifest.py"
    )


def _no_git(monkeypatch):
    from src.pipelines import perturbation as pt

    monkeypatch.setattr(pt, "_git", lambda *args: None)
    return pt


def test_without_git_provenance_is_the_same_as_with_git(monkeypatch):
    from app import limits
    from src.pipelines import perturbation as pt

    _need_history()
    with_git = pt.load_prediction()[1]
    _no_git(monkeypatch)
    without = pt.load_prediction()[1]
    assert without == with_git  # commit, modified flag, model, decoding, checksums
    assert without.source_commit and without.modified_since_commit is False
    assert limits.prediction_version(without) == limits.prediction_version(with_git)


def test_without_git_a_changed_prediction_file_is_reported_as_modified(monkeypatch, tmp_path):
    pt = _no_git(monkeypatch)
    manifest = json.loads(pt.REFERENCE_MANIFEST.read_text(encoding="utf-8"))
    entry = manifest["benchmarks/gpu_reference/greedy"]
    entry["file_sha256"]["predicted_lfc.npy"] = "0" * 64  # as if the file had changed
    fake = tmp_path / "manifest.json"
    fake.write_text(json.dumps(manifest))
    monkeypatch.setattr(pt, "REFERENCE_MANIFEST", fake)
    provenance = pt.load_prediction()[1]
    assert provenance.source_commit == entry["commit"]
    assert provenance.modified_since_commit is True


def test_without_git_or_manifest_the_rest_of_the_provenance_remains(monkeypatch, tmp_path):
    pt = _no_git(monkeypatch)
    monkeypatch.setattr(pt, "REFERENCE_MANIFEST", tmp_path / "missing.json")
    p = pt.load_prediction()[1]
    assert p.source_commit is None and p.modified_since_commit is None
    assert p.model_id == "google/cellgemma-e4b" and p.decoding == "greedy"
    assert p.accelerator == "Tesla T4" and "torch" in p.framework
    assert set(p.file_sha256) == set(pt.RUN_FILES) and all(
        len(h) == 64 for h in p.file_sha256.values()
    )


def test_the_app_shows_the_commit_without_git(google, monkeypatch):
    pt = _no_git(monkeypatch)
    commit = json.loads(pt.REFERENCE_MANIFEST.read_text(encoding="utf-8"))[
        "benchmarks/gpu_reference/greedy"
    ]
    resources.prediction.clear()
    try:
        at = session("live")
        assert commit["commit"][:12] in page_text(at)
        ask(at)
        assert report_of(at).provenance.source_commit == commit["commit"]
    finally:
        resources.prediction.clear()


def test_a_shallow_clone_uses_the_manifest(monkeypatch):
    from src.pipelines import perturbation as pt

    real = pt._git
    tip = "f" * 40

    def shallow(*args):
        if args[:2] == ("rev-parse", "--is-shallow-repository"):
            return "true"
        if args[:1] == ("log",):
            return tip  # what a depth-1 clone answers
        return real(*args)

    monkeypatch.setattr(pt, "_git", shallow)
    manifest = json.loads(pt.REFERENCE_MANIFEST.read_text(encoding="utf-8"))
    p = pt.load_prediction()[1]
    assert p.source_commit == manifest["benchmarks/gpu_reference/greedy"]["commit"] != tip
    assert p.modified_since_commit is False
