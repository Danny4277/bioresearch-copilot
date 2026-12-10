"""Personal API keys: isolation, routing, quota state, clearing and exports. Offline.

Requests go through the real ``google-genai`` client and the real ``GeminiProvider`` and
``resources.personal_provider`` code paths; only the HTTP transport is replaced, by an
``httpx2.MockTransport`` that records which API key each request carried and answers from
the committed fixtures. Every socket connection is refused for the duration of each test,
and every key here is a fabricated string.

Two ``AppTest`` instances in one process stand for two visitors: they have separate
``st.session_state`` but share ``st.cache_resource``, exactly as two browser sessions on one
Streamlit server do — so a key that leaked into a process-wide cache would show up here.
"""

import copy
import gc
import json
import logging
import os
import pickle
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest

if os.environ.get("BIOCOPILOT_REQUIRE_LLM_TESTS") == "1":
    import httpx2
    from google import genai  # noqa: F401
else:
    pytest.importorskip("google.genai", reason='requires pip install -e ".[llm]"')
    httpx2 = pytest.importorskip("httpx2", reason="the google-genai HTTP client")

from google.genai.types import HttpOptions, HttpRetryOptions  # noqa: E402

from app import access  # noqa: E402
from src.models import llm as llm_module  # noqa: E402
from src.models.llm import GeminiProvider, LLMError  # noqa: E402
from src.pipelines.render import render_markdown  # noqa: E402
from src.pipelines.schemas import empty_llm_report  # noqa: E402
from src.retrieval import europe_pmc  # noqa: E402
from tests.test_app import APP, generate_button, question_box, widget  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "gemini_errors"
# Fabricated, never valid. Shaped like real keys so redaction patterns would match them.
SHARED_KEY = "AIzaSHAREDsharedSHAREDsharedSHAREDshared0"
KEY_A = "AIzaVISITORaVISITORaVISITORaVISITORaaaa1"
KEY_B = "AIzaVISITORbVISITORbVISITORbVISITORbbbb2"
ALL_KEYS = (SHARED_KEY, KEY_A, KEY_B)
TABS = ["Report", "Publications", "Prediction", "Provenance"]


def body(kind, name):
    return json.loads((FIXTURES / kind / name).read_text())


def success_payload():
    text = empty_llm_report(
        "Fixture report: no real model was called.", "Served by the mocked transport."
    ).model_dump_json()
    return {
        "candidates": [
            {"content": {"parts": [{"text": text}], "role": "model"}, "finishReason": "STOP"}
        ],
        "modelVersion": "gemini-3.8-flash-001",
        "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3, "totalTokenCount": 10},
    }


class Google:
    """The mocked Gemini endpoint: what each key gets back, and every request it saw."""

    def __init__(self):
        self.requests: list[str] = []  # the API key on each request, in order
        self.answers: dict[str, tuple[int, dict]] = {}
        #: The HTTP client's timeout settings on each request, as the transport saw them.
        self.timeouts: list[dict | None] = []
        #: How many of the next requests time out on the client side.
        self.time_out_next = 0

    def answer(self, key, status, payload):
        self.answers[key] = (status, payload)

    def handler(self, request):
        key = request.headers.get("x-goog-api-key", "")
        self.requests.append(key)
        self.timeouts.append(request.extensions.get("timeout"))
        if self.time_out_next:
            self.time_out_next -= 1
            raise httpx2.ReadTimeout("The read operation timed out", request=request)
        status, payload = self.answers.get(key, (200, success_payload()))
        return httpx2.Response(status, json=payload)

    def count(self, key):
        return self.requests.count(key)


@pytest.fixture
def google(monkeypatch, tmp_path):
    """Offline guard, a shared key in the environment, and the mocked endpoint."""

    def refuse(*args, **kwargs):
        raise AssertionError(f"a test tried to open a real network connection: {args!r}")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)

    endpoint = Google()

    def client_kwargs():
        return {
            "http_options": HttpOptions(
                client_args={"transport": httpx2.MockTransport(endpoint.handler)},
                retry_options=HttpRetryOptions(attempts=1),
            )
        }

    # Every genai.Client the app builds — shared or personal — goes through this.
    monkeypatch.setattr(llm_module, "_client_kwargs", client_kwargs)
    # The retry policy is unchanged; only its waiting is skipped (a RetryInfo delay of 39 s
    # would otherwise sleep for real).
    defaults = dict(GeminiProvider.__init__.__kwdefaults__)
    defaults["sleep"] = lambda seconds: None
    monkeypatch.setattr(GeminiProvider.__init__, "__kwdefaults__", defaults)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", SHARED_KEY)
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("BIOCOPILOT_HOSTED", "1")
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(_index(tmp_path)))  # ignored when hosted
    # Hosted mode builds its index per report from Europe PMC: an offline stand-in for the
    # search, and the offline hashing embedder in place of EmbeddingGemma.
    monkeypatch.setenv("BIOCOPILOT_EMBEDDING_MODEL", "hashing-256")
    monkeypatch.setattr(europe_pmc, "search", offline_europe_pmc)

    from app import resources

    resources.provider.clear()  # a fresh shared provider on the mocked transport
    yield endpoint
    resources.provider.clear()


def fixture_papers():
    from src.retrieval.europe_pmc import Paper

    return [
        Paper(
            id=str(i),
            source="MED",
            pmid=str(i),
            title=f"MYC and K562 study {i}",
            abstract=f"MYC knockdown in K562 cells altered erythroid genes, study {i}.",
        )
        for i in range(1, 6)
    ]


def offline_europe_pmc(query, max_results=25, **kwargs):
    """Stands in for ``europe_pmc.search``: the same five papers for every query."""
    return fixture_papers()[:max_results]


def _index(tmp_path):
    from src.models.embeddings import HashingEmbedder
    from src.retrieval.vector_store import VectorStore

    embedder = HashingEmbedder(256)
    store = VectorStore(embedder.model_id, embedder.dim)
    store.add_papers(fixture_papers(), embedder)
    store.save(tmp_path / "index")
    return tmp_path / "index"


def session(mode):
    """A new visitor: their own AppTest, so their own session state."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["mode"] = mode
    at.run()
    assert not at.exception
    return at


def key_field(at):
    return next(t for t in at.text_input if t.label == "Your Gemini API key")


def enter_key(at, key, button="Use this key for this session"):
    key_field(at).input(key)
    next(b for b in at.button if b.label == button).click().run()
    assert not at.exception


def ask(at, question="Does MYC knockdown change erythroid genes?"):
    question_box(at).set_value(question)
    generate_button(at).click().run()
    assert not at.exception


def switch(at, mode):
    widget(at, "radio", "mode").set_value(mode).run()
    assert not at.exception


def state_dump(at) -> str:
    """Everything this session's state holds, widget values included, as a dump prints it."""
    return repr(at.session_state)


def page_text(at) -> str:
    parts = []
    for kind in ("markdown", "caption", "info", "warning", "error", "success", "code", "text"):
        parts += [str(getattr(e, "value", "")) for e in at.get(kind)]
    parts += [str(t.value) for t in at.text_input]
    return "\n".join(parts)


def exports(at):
    report = at.session_state.reports[at.session_state.current[at.session_state.mode]]
    return report, report.model_dump_json(indent=2), render_markdown(report)


def live_personal_providers():
    gc.collect()
    return [
        o for o in gc.get_objects() if isinstance(o, GeminiProvider) and o.key_source == "explicit"
    ]


# ----------------------------------------------------------------------------- units


def test_a_personal_key_never_shows_itself_and_cannot_be_serialised():
    key, problem = access.check_key(f"  {KEY_A}\n")
    assert problem is None and key.reveal() == KEY_A  # surrounding whitespace removed
    assert KEY_A not in repr(key) and KEY_A not in str(key) and KEY_A not in f"{key}"
    assert KEY_A not in repr({"personal_key": key})
    with pytest.raises(TypeError, match="session-only"):
        pickle.dumps(key)
    with pytest.raises(TypeError, match="session-only"):
        copy.deepcopy(key)
    other, _ = access.check_key(KEY_A)
    assert key != other  # never compared by value


@pytest.mark.parametrize(
    "raw,why",
    [
        ("", "Paste a Gemini API key first."),
        ("   ", "Paste a Gemini API key first."),
        ("AIza with a space", "contain no spaces"),
        ("AIzaline\nbreak", "contain no spaces"),
        ("AIzaété", "does not look like"),
        ("A" * 201, "too long"),
    ],
)
def test_malformed_input_is_refused_without_being_echoed(raw, why):
    key, problem = access.check_key(raw)
    assert key is None and why in problem
    if raw.strip():
        assert raw.strip() not in problem


def test_an_explicit_key_is_sent_instead_of_the_environments(google):
    before = dict(os.environ)
    provider = GeminiProvider("gemini-3.8-flash", api_key=KEY_A)
    provider.generate_json(system="s", prompt="p", schema={"type": "object"})
    assert google.requests == [KEY_A]  # not SHARED_KEY, though it is in the environment
    assert dict(os.environ) == before  # nothing written to the environment
    assert KEY_A not in repr(provider) and "explicit" in repr(provider)
    assert not any(KEY_A in str(v) for v in vars(provider).values())


def test_an_empty_explicit_key_is_refused_before_any_request(google):
    with pytest.raises(LLMError, match="empty"):
        GeminiProvider("gemini-3.8-flash", api_key="  ")
    assert google.requests == []


def test_the_personal_provider_is_built_per_request_and_never_cached(google):
    from app import resources

    assert not hasattr(resources.personal_provider, "clear")  # not an st.cache_* function
    a = resources.personal_provider("gemini-3.8-flash", KEY_A)
    b = resources.personal_provider("gemini-3.8-flash", KEY_A)
    assert a is not b


# ----------------------------------------------------------------------------- two visitors


def test_two_visitors_keys_stay_in_their_own_sessions_and_route_correctly(google):
    alice, bob = session("personal"), session("personal")
    enter_key(alice, KEY_A)
    assert bob.session_state.personal_key is None  # Alice's key is not Bob's
    enter_key(bob, KEY_B)

    ask(alice)
    ask(bob)
    ask(alice, "Is GYPB a marker of erythroid differentiation?")
    assert google.requests == [KEY_A, KEY_B, KEY_A]
    assert google.count(SHARED_KEY) == 0  # neither personal request touched the shared key

    for visitor, mine, theirs in ((alice, KEY_A, KEY_B), (bob, KEY_B, KEY_A)):
        dump = state_dump(visitor)
        assert mine not in dump and theirs not in dump  # held, but never printable
        assert mine not in page_text(visitor) and theirs not in page_text(visitor)
        assert not any(t.value for t in visitor.text_input if t.label == "Your Gemini API key")
    assert live_personal_providers() == []  # each request's provider has been dropped


def test_a_personal_session_and_a_shared_session_use_their_own_keys(google):
    alice, carol = session("personal"), session("live")
    enter_key(alice, KEY_A)
    ask(carol)
    ask(alice)
    ask(carol, "Is GYPB a marker of erythroid differentiation?")
    assert google.requests == [SHARED_KEY, KEY_A, SHARED_KEY]
    assert carol.session_state.personal_key is None
    assert KEY_A not in state_dump(carol)


def test_a_set_personal_key_is_not_used_by_the_shared_live_mode(google):
    alice = session("personal")
    enter_key(alice, KEY_A)
    switch(alice, "live")
    ask(alice)
    assert google.requests == [SHARED_KEY]  # the live mode is the shared key, always
    switch(alice, "personal")
    ask(alice)
    assert google.requests == [SHARED_KEY, KEY_A]


def test_quota_state_is_separate_per_key_and_per_visitor(google):
    daily = body("synthetic", "429-daily-quota-failure.json")
    google.answer(KEY_A, 429, daily)
    alice, bob = session("personal"), session("personal")
    enter_key(alice, KEY_A)
    enter_key(bob, KEY_B)

    ask(alice)  # Alice's project is out of daily quota
    assert generate_button(alice).disabled
    assert set(alice.session_state.pauses) == {access.PERSONAL_SCOPE}
    warning = " ".join(w.value for w in alice.warning)
    assert "The daily Gemini quota for your key's project is used up" in warning
    assert "Next scheduled reset:" in warning and access.NO_FALLBACK in warning

    assert not bob.session_state.pauses  # Bob's session never saw it
    ask(bob)
    assert not generate_button(bob).disabled

    switch(alice, "live")  # Alice's shared-key mode is a different quota
    assert not generate_button(alice).disabled
    ask(alice)
    assert google.requests == [KEY_A, KEY_B, SHARED_KEY]


def test_shared_exhaustion_does_not_pause_a_personal_key(google):
    google.answer(SHARED_KEY, 429, body("synthetic", "429-daily-quota-failure.json"))
    alice = session("live")
    ask(alice)
    assert generate_button(alice).disabled
    from app import resources

    assert resources.hosting().shared_pause.current() is not None
    assert not alice.session_state.pauses  # the shared pause is process-wide now
    switch(alice, "personal")
    enter_key(alice, KEY_A)
    assert not generate_button(alice).disabled
    ask(alice)
    assert google.requests == [SHARED_KEY, KEY_A]
    assert alice.session_state.reports[alice.session_state.current["personal"]].status != (
        "llm_error"
    )


@pytest.mark.parametrize(
    "status,kind,name",
    [
        (429, "synthetic", "429-daily-quota-failure.json"),
        (429, "synthetic", "429-per-minute-with-retry-info.json"),
        (429, "synthetic", "429-bare.json"),
        (503, "synthetic", "503-unavailable.json"),
        (402, "synthetic", "402-billing.json"),
        (400, "real", "400-api-key-invalid.json"),
        (403, "real", "403-permission-denied-no-key.json"),
    ],
)
def test_a_failed_personal_key_never_falls_back_to_the_shared_key(google, status, kind, name):
    google.answer(KEY_A, status, body(kind, name))
    alice = session("personal")
    enter_key(alice, KEY_A)
    ask(alice)
    assert google.count(SHARED_KEY) == 0
    assert set(google.requests) == {KEY_A}
    report = alice.session_state.reports[alice.session_state.current["personal"]]
    assert report.status == "llm_error"
    assert access.NO_FALLBACK in page_text(alice)
    assert not any(b.label == "Live report (shared free-tier key)" for b in alice.button)


def test_a_rejected_key_is_removed_and_the_form_returns(google):
    google.answer(KEY_A, 400, body("real", "400-api-key-invalid.json"))
    alice = session("personal")
    enter_key(alice, KEY_A)
    ask(alice)
    assert google.requests == [KEY_A]  # one request, never retried
    assert alice.session_state.personal_key is None
    errors = " ".join(e.value for e in alice.error)
    assert "Your personal API key was rejected" in errors and "removed" in errors
    assert key_field(alice).value == ""
    assert generate_button(alice).disabled
    assert not alice.session_state.pauses  # a rejected key is not a quota problem


def test_malformed_input_in_the_app_sends_nothing_and_stores_nothing(google):
    alice = session("personal")
    enter_key(alice, "AIza with spaces in it")
    assert any("contain no spaces" in e.value for e in alice.error)
    assert alice.session_state.personal_key is None
    assert "AIza with spaces in it" not in page_text(alice)
    assert generate_button(alice).disabled
    assert google.requests == []


def test_removing_the_key_forgets_it_and_its_pause(google):
    google.answer(KEY_A, 429, body("synthetic", "429-daily-quota-failure.json"))
    alice = session("personal")
    enter_key(alice, KEY_A)
    ask(alice)
    assert access.PERSONAL_SCOPE in alice.session_state.pauses
    next(b for b in alice.button if b.key == "remove_personal_key").click().run()
    assert not alice.exception
    assert alice.session_state.personal_key is None
    assert not alice.session_state.pauses  # the pause was that key's project's
    assert generate_button(alice).disabled  # no key, so nothing can be sent
    assert key_field(alice).value == ""
    assert google.requests == [KEY_A]

    enter_key(alice, KEY_B)  # a different key starts fresh
    ask(alice, "Is GYPB a marker of erythroid differentiation?")
    assert google.requests == [KEY_A, KEY_B]


def test_switching_modes_keeps_the_key_and_keeps_reports_apart(google):
    alice = session("personal")
    enter_key(alice, KEY_A)
    ask(alice)
    personal_report = alice.session_state.current["personal"]
    for mode in ("example", "local", "live", "example", "personal"):
        switch(alice, mode)
        assert alice.session_state.personal_key is not None
    assert alice.session_state.current == {"personal": personal_report}  # not shown in live
    assert [t.label for t in alice.tabs] == TABS
    assert google.requests == [KEY_A]


def test_personal_reports_record_the_key_source_never_the_key(google, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    alice = session("personal")
    enter_key(alice, KEY_A)
    ask(alice)
    report, as_json, as_markdown = exports(alice)
    assert report.status != "llm_error"
    assert report.generation.settings["key_source"] == "personal"
    assert len(alice.get("download_button")) == 2
    out, err = capsys.readouterr()
    surfaces = {
        "report": repr(report),
        "json": as_json,
        "markdown": as_markdown,
        "provenance": report.provenance.model_dump_json() + report.generation.model_dump_json(),
        "page": page_text(alice),
        "session": state_dump(alice),
        "logs": "\n".join(r.getMessage() for r in caplog.records),
        "stdout": out,
        "stderr": err,
    }
    for where, text in surfaces.items():
        for key in ALL_KEYS:
            assert key not in text, f"a key reached {where}"
        assert "AIza" not in text, f"a key-shaped string reached {where}"


def test_shared_reports_record_the_shared_key_source(google):
    carol = session("live")
    ask(carol)
    report, as_json, _ = exports(carol)
    assert report.generation.settings["key_source"] == "shared"
    assert SHARED_KEY not in as_json


def test_the_disclosure_and_instructions_are_shown_before_a_key_is_entered(google):
    alice = session("personal")
    page = page_text(alice)
    assert "transmitted to the server hosting this app" in page
    assert "Google's Gemini API data-use terms" in page
    assert "responsible for your own project's billing configuration" in page
    assert access.GEMINI_TERMS_URL in page and access.DATA_PRIVACY_URL in page
    assert access.AI_STUDIO_KEY_URL in page
    assert generate_button(alice).disabled  # nothing can be sent without a key


# ----------------------------------------------------------------------------- Step 3 review
# A key whose shape ``redact`` does not recognise, so only the explicit scrub can catch it.
ODD_KEY = "personal-key-NOT-aiza-shaped-1234567890ABCDEF"


@pytest.fixture
def closes(monkeypatch):
    """Clients closed explicitly by a provider, by id. The real close still runs.

    ``genai.Client.__del__`` also closes a client when it is garbage-collected; that
    implicit close is not what is being tested, so only closes made from inside
    ``GeminiProvider.close`` are recorded.
    """
    calls = []
    original = GeminiProvider.close

    def close(self):
        client = self._client
        if client is not None and self._owns_client:
            calls.append(id(client))
        return original(self)

    monkeypatch.setattr(GeminiProvider, "close", close)
    return calls


def test_the_provider_closes_its_own_client_once_and_refuses_reuse(google, closes):
    provider = GeminiProvider("gemini-3.8-flash", api_key=KEY_A)
    provider.generate_json(system="s", prompt="p", schema={"type": "object"})
    provider.close()
    provider.close()  # idempotent
    assert len(closes) == 1
    with pytest.raises(LLMError, match="closed"):
        provider.generate_json(system="s", prompt="p", schema={"type": "object"})
    shared = SimpleNamespace(close=lambda: pytest.fail("closed a client it did not create"))
    GeminiProvider("gemini-3.8-flash", client=shared).close()
    assert len(closes) == 1


@pytest.mark.parametrize("outcome", ["success", "daily", "invalid_key", "server", "pipeline_crash"])
def test_personal_clients_are_closed_after_every_request(google, closes, monkeypatch, outcome):
    if outcome == "daily":
        google.answer(KEY_A, 429, body("synthetic", "429-daily-quota-failure.json"))
    elif outcome == "invalid_key":
        google.answer(KEY_A, 400, body("real", "400-api-key-invalid.json"))
    elif outcome == "server":
        google.answer(KEY_A, 503, body("synthetic", "503-unavailable.json"))
    elif outcome == "pipeline_crash":
        import src.pipelines.research_pipeline as rp

        def crash(*args, **kwargs):
            raise RuntimeError("unexpected pipeline failure")

        monkeypatch.setattr(rp, "run_research", crash)
    alice = session("personal")
    enter_key(alice, KEY_A)
    ask(alice)
    assert len(closes) == 1  # the one personal client of the one request
    assert live_personal_providers() == []


def test_a_resource_failure_after_the_provider_exists_still_closes_it(google, closes, monkeypatch):
    from app import resources

    def broken(model_id):
        raise OSError("embedding model unavailable")

    monkeypatch.setattr(resources, "embedder", broken)
    alice = session("personal")
    enter_key(alice, KEY_A)
    ask(alice)
    assert any("Could not load the live resources" in e.value for e in alice.error)
    assert len(closes) == 1 and google.requests == []


def test_the_shared_client_is_never_closed_by_a_request(google, closes):
    carol = session("live")
    ask(carol)
    ask(carol, "Is GYPB a marker of erythroid differentiation?")
    assert closes == [] and google.requests == [SHARED_KEY, SHARED_KEY]


def widget_keys(at):
    state = at.session_state._state.filtered_state
    return [k for k in state if str(k).startswith(access.KEY_WIDGET_PREFIX)]


def test_removing_the_key_clears_the_reference_the_widget_state_and_the_pause(google):
    google.answer(KEY_A, 429, body("synthetic", "429-daily-quota-failure.json"))
    alice = session("personal")
    first_widgets = widget_keys(alice)
    enter_key(alice, KEY_A)
    ask(alice)
    assert alice.session_state.personal_key is not None
    assert access.PERSONAL_SCOPE in alice.session_state.pauses
    next(b for b in alice.button if b.key == "remove_personal_key").click().run()
    assert alice.session_state.personal_key is None
    assert access.PERSONAL_SCOPE not in alice.session_state.pauses
    assert not set(first_widgets) & set(widget_keys(alice))  # the old field's state is gone
    for name in widget_keys(alice):
        assert alice.session_state[name] in ("", None)
    assert KEY_A not in state_dump(alice)


def test_replacing_the_key_clears_its_pause_and_leaves_the_shared_key_alone(google):
    google.answer(SHARED_KEY, 429, body("synthetic", "429-daily-quota-failure.json"))
    google.answer(KEY_A, 429, body("synthetic", "429-daily-quota-failure.json"))
    alice = session("live")
    ask(alice)  # the shared key's daily quota is used up
    from app import resources

    shared_pause = resources.hosting().shared_pause.current()
    assert shared_pause is not None
    switch(alice, "personal")
    enter_key(alice, KEY_A)
    ask(alice)  # and so is the first personal key's project
    assert set(alice.session_state.pauses) == {access.PERSONAL_SCOPE}

    enter_key(alice, KEY_B, button="Replace the key")
    assert not alice.session_state.pauses  # the old key's pause is gone
    assert resources.hosting().shared_pause.current() == shared_pause  # unchanged
    assert not generate_button(alice).disabled
    ask(alice, "Is GYPB a marker of erythroid differentiation?")
    assert google.requests == [SHARED_KEY, KEY_A, KEY_B]
    switch(alice, "live")
    assert generate_button(alice).disabled  # the shared pause still stands


def all_surfaces(at, caplog, capsys):
    formatter = logging.Formatter("%(message)s %(exc_info)s")
    out, err = capsys.readouterr()
    reports = at.session_state.reports.values()
    return {
        "page": page_text(at) + " ".join(str(e) for e in at.exception),
        "session": state_dump(at),
        "logs": "\n".join(formatter.format(r) + str(r.exc_text) for r in caplog.records),
        "stdout": out,
        "stderr": err,
        "exports": "\n".join(r.model_dump_json() + render_markdown(r) for r in reports),
    }


def assert_no_key(surfaces, key):
    for where, text in surfaces.items():
        assert key not in text, f"the key reached {where}"


def test_an_sdk_exception_quoting_the_key_reaches_no_surface(google, caplog, capsys):
    caplog.set_level(logging.DEBUG)

    def handler(request):
        google.requests.append(request.headers.get("x-goog-api-key", ""))
        raise RuntimeError(f"transport exploded while sending {ODD_KEY}")

    google.handler = handler
    alice = session("personal")
    enter_key(alice, ODD_KEY)
    ask(alice)
    assert not alice.exception  # no traceback for the frontend
    assert google.requests[0] == ODD_KEY
    report = alice.session_state.reports[alice.session_state.current["personal"]]
    assert report.status == "llm_error"
    record = alice.session_state.failures[alice.session_state.current["personal"]]
    failure, message = record.failure, record.message
    assert ODD_KEY not in (failure.detail or "") and ODD_KEY not in message
    assert_no_key(all_surfaces(alice, caplog, capsys), ODD_KEY)


def test_a_client_construction_error_quoting_the_key_is_scrubbed(
    google, monkeypatch, caplog, capsys
):
    from google.genai import Client

    def explode(self, *args, **kwargs):
        raise ValueError(f"cannot use api_key={kwargs.get('api_key')}")

    monkeypatch.setattr(Client, "__init__", explode)
    alice = session("personal")
    enter_key(alice, ODD_KEY)
    ask(alice)
    assert not alice.exception
    assert any("[redacted]" in e.value for e in alice.error)
    assert_no_key(all_surfaces(alice, caplog, capsys), ODD_KEY)


def test_an_unexpected_pipeline_error_quoting_the_key_is_scrubbed(
    google, monkeypatch, caplog, capsys
):
    import src.pipelines.research_pipeline as rp

    def crash(*args, **kwargs):
        raise KeyError(f"lost {ODD_KEY}")

    monkeypatch.setattr(rp, "run_research", crash)
    alice = session("personal")
    enter_key(alice, ODD_KEY)
    ask(alice)
    assert not alice.exception
    assert any("Unexpected error (KeyError)" in e.value for e in alice.error)
    assert_no_key(all_surfaces(alice, caplog, capsys), ODD_KEY)


def test_llm_errors_do_not_chain_the_sdk_exception():
    from types import SimpleNamespace

    from tests.test_llm import FakeModels

    class Boom(Exception):
        code = 429

    provider = GeminiProvider(
        "gemini-3.8-flash", client=SimpleNamespace(models=FakeModels([Boom("x")])), max_retries=0
    )
    with pytest.raises(LLMError) as info:
        provider.generate_json(system="s", prompt="p", schema={"type": "object"})
    assert info.value.__cause__ is None and info.value.__suppress_context__


@pytest.mark.parametrize("mode", ["live", "personal"])
def test_both_live_modes_warn_against_sensitive_questions(google, mode):
    at = session(mode)
    captions = " ".join(c.value for c in at.caption)
    for words in ("patient information", "confidential research", "unpublished sensitive data"):
        assert words in captions
    if mode == "personal":
        assert "do not submit patient information" in access.PERSONAL_DISCLOSURE
        assert "do not submit patient" in page_text(at)


def test_local_reports_are_not_labelled_as_the_hosted_shared_key(google, monkeypatch):
    monkeypatch.delenv("BIOCOPILOT_HOSTED")
    local = session("live")
    widget(local, "toggle", "fetch").set_value(False).run()  # local index only (offline)
    ask(local)
    report, as_json, as_markdown = exports(local)
    assert report.generation.settings["key_source"] == "local_environment"
    assert '"shared"' not in as_json
    assert access.key_source("live", hosted=True) == "shared"
    assert access.key_source("live", hosted=False) == "local_environment"
    assert access.key_source("personal", hosted=False) == "personal"
