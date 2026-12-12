# ruff: noqa: F811  (the google fixture is imported from test_personal_key)
"""Step 4 in the running app: several visitors, one process. Offline.

Same harness as ``test_personal_key``: the real ``google-genai`` client and providers over
an ``httpx2.MockTransport`` that records the key on every outbound request, sockets
refused, fabricated keys. Each ``AppTest`` is one visitor; all share the process-wide
``resources.hosting()`` exactly as browser sessions on one server do. Europe PMC is
replaced by an offline stand-in (``offline_europe_pmc``) and EmbeddingGemma by the
hashing embedder, so the hosted runtime index works without a network.
"""

import json
from datetime import timedelta

import pytest

from app import access, content, limits, resources
from tests.test_app import APP, generate_button, question_box, widget
from tests.test_personal_key import (  # noqa: F401  (google is a fixture)
    KEY_A,
    SHARED_KEY,
    body,
    enter_key,
    google,
    page_text,
    state_dump,
)

SUGGESTION_LABEL, SUGGESTION = content.SUGGESTED_QUESTIONS[0]
OTHER_LABEL, OTHER_SUGGESTION = content.SUGGESTED_QUESTIONS[1]
OWN_QUESTION = "Does MYC knockdown change erythroid genes?"


def visitor(mode="live", k=None):
    """A new browser session. Without ``k`` it keeps the approved (cacheable) settings."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["mode"] = mode
    at.run()
    assert not at.exception
    if k is not None:
        widget(at, "slider", "k").set_value(k).run()
    return at


def ask(at, question=OWN_QUESTION, regenerate=False):
    question_box(at).set_value(question)
    if regenerate:
        widget(at, "checkbox", "regenerate").check()
    generate_button(at).click().run()
    assert not at.exception


def hosting():
    return resources.hosting()


def current_report(at, mode="live"):
    return at.session_state.reports[at.session_state.current[mode]]


def notices(at):
    return " ".join(w.value for w in at.warning) + " " + " ".join(e.value for e in at.error)


def json_export(at):
    from app import views

    key = at.session_state.current["live"]
    return json.loads(
        views.export_json(at.session_state.reports[key], at.session_state.served.get(key))
    )


def markdown_export(at):
    from app import views

    key = at.session_state.current["live"]
    return views.export_markdown(
        at.session_state.reports[key], "", at.session_state.served.get(key)
    )


# ----------------------------------------------------------------------------- concurrency


@pytest.mark.parametrize("mode", ["live", "personal"])
def test_a_second_visitor_is_told_the_app_is_busy_and_nothing_is_sent(google, mode):
    alice = visitor(mode)
    if mode == "personal":
        enter_key(alice, KEY_A)
    assert hosting().gate.try_acquire()  # another visitor's report is being generated
    ask(alice)
    assert "Another report is being generated right now" in notices(alice)
    assert access.HOSTING_NOT_GEMINI in notices(alice)
    assert google.requests == [] and alice.session_state.shared_reports_used == 0
    hosting().gate.release()
    ask(alice)
    assert len(google.requests) == 1 and hosting().gate.active == 0


@pytest.mark.parametrize(
    "outcome", ["success", "server_error", "daily", "pipeline_crash", "budget", "kill_switch"]
)
def test_the_slot_is_always_released(google, monkeypatch, outcome):
    if outcome == "server_error":
        google.answer(SHARED_KEY, 503, body("synthetic", "503-unavailable.json"))
    elif outcome == "daily":
        google.answer(SHARED_KEY, 429, body("synthetic", "429-daily-quota-failure.json"))
    elif outcome == "pipeline_crash":
        import src.pipelines.research_pipeline as rp

        monkeypatch.setattr(rp, "run_research", lambda *a, **k: 1 / 0)
    elif outcome == "budget":
        monkeypatch.setenv(limits.ENV_SHARED_DAILY, "1")
        google.answer(SHARED_KEY, 503, body("synthetic", "503-unavailable.json"))
    alice = visitor()
    if outcome == "kill_switch":
        # switched on after the page loaded: the per-attempt guard must stop the request
        hosting_ = hosting()
        guard = hosting_.shared_attempt_guard

        def switched_on(shared_off, all_off=lambda: False, count_budget=True):
            assert count_budget  # hosted: the daily budget is charged
            return guard(lambda: True, all_off, count_budget)

        monkeypatch.setattr(hosting_, "shared_attempt_guard", switched_on)
    ask(alice)
    assert hosting().gate.active == 0
    if outcome == "kill_switch":
        assert google.requests == []
        assert "switched off by the administrator" in current_report(alice).generation.error


# ----------------------------------------------------------------------------- budget


def test_the_budget_counts_retries_and_then_stops_every_visitor(google, monkeypatch):
    monkeypatch.setenv(limits.ENV_SHARED_DAILY, "3")
    google.answer(SHARED_KEY, 503, body("synthetic", "503-unavailable.json"))
    alice = visitor()
    ask(alice)
    assert google.requests == [SHARED_KEY] * 3  # 1 + 2 retries; the 4th was refused
    assert hosting().budget.used == 3 and hosting().budget.remaining == 0
    text = notices(alice)
    assert "This app's daily budget for the shared key is used up" in text
    assert access.HOSTING_NOT_GEMINI in text and "restarts at" in text
    assert generate_button(alice).disabled

    bob = visitor()  # a different session sees the process-wide budget
    assert generate_button(bob).disabled
    assert "This app's daily budget for the shared key is used up" in notices(bob)
    bob_personal = visitor("personal")  # a personal key is not this app's budget
    enter_key(bob_personal, KEY_A)
    ask(bob_personal)
    assert google.requests[-1] == KEY_A and hosting().budget.used == 3


def test_the_budget_resets_at_midnight_pacific(google, monkeypatch):
    monkeypatch.setenv(limits.ENV_SHARED_DAILY, "1")
    alice = visitor()
    ask(alice)
    assert generate_button(alice).disabled
    reset = hosting().budget.resets_at()
    hosting().clock = lambda: reset
    alice.run()
    assert not generate_button(alice).disabled
    ask(alice, OTHER_SUGGESTION)
    assert len(google.requests) == 2


def test_concurrent_visitors_cannot_oversubscribe_the_budget(google, monkeypatch):
    """Reservations from many threads against one Hosting: the app's own guard, raced."""
    monkeypatch.setenv(limits.ENV_SHARED_DAILY, "5")
    from tests.test_limits import hammer

    guard = hosting().shared_attempt_guard(lambda: False)

    def attempt():
        try:
            guard()
            return True
        except limits.HostingLimit:
            return False

    assert sum(hammer(40, attempt)) == 5


# ----------------------------------------------------------------------------- session limit


def test_three_fresh_shared_reports_per_session(google):
    alice = visitor(k=8)  # not cacheable: every report is fresh
    for i in range(3):
        ask(alice, f"{OWN_QUESTION} ({i})")
    assert alice.session_state.shared_reports_used == 3
    assert generate_button(alice).disabled
    assert "You have used this session's 3 shared-key reports" in notices(alice)
    assert access.HOSTING_NOT_GEMINI in notices(alice)
    bob = visitor(k=8)
    assert not generate_button(bob).disabled
    personal = visitor("personal")
    personal.session_state.shared_reports_used = 3
    enter_key(personal, KEY_A)
    assert not generate_button(personal).disabled  # the allowance is for the shared key
    assert len(google.requests) == 3


def test_cached_reports_do_not_use_the_session_allowance(google):
    alice = visitor()
    ask(alice, SUGGESTION)
    for _ in range(4):
        bob = visitor()
        ask(bob, SUGGESTION)
        assert bob.session_state.shared_reports_used == 0
    assert len(google.requests) == 1


# ----------------------------------------------------------------------------- question length


def test_a_question_over_the_limit_never_reaches_gemini(google):
    alice = visitor()
    box = question_box(alice)
    assert box.max_chars == 2000  # the browser stops typing at the limit
    ask(alice, "x" * 2001)
    assert google.requests == [] or len(current_report(alice).question) <= 2000
    ask(alice, "MYC? " + "y" * 1990)  # 1995 characters is fine
    assert len(current_report(alice).question) == 1995


def test_the_server_rejects_an_over_long_question_before_anything_else(google, monkeypatch):
    """The browser limit can be bypassed; the server's check comes first in any case.
    With the widget's limit lifted, a 2001-character question is refused unsent."""
    import streamlit as st

    original = st.text_area

    def no_browser_limit(*args, **kwargs):
        kwargs.pop("max_chars", None)
        return original(*args, **kwargs)

    monkeypatch.setattr(st, "text_area", no_browser_limit)
    alice = visitor()
    ask(alice, "x" * 2001)
    assert "Questions are limited to 2,000 characters" in notices(alice)
    assert google.requests == [] and alice.session_state.shared_reports_used == 0
    assert hosting().budget.used == 0 and hosting().gate.active == 0


# ----------------------------------------------------------------------------- shared pause


def test_shared_daily_exhaustion_pauses_every_visitor_until_the_reset(google):
    google.answer(SHARED_KEY, 429, body("synthetic", "429-daily-quota-failure.json"))
    alice = visitor()
    ask(alice)
    bob = visitor()  # never made a request
    assert generate_button(bob).disabled
    text = notices(bob)
    assert "Today's shared free-tier Gemini quota is used up" in text
    assert access.HOSTING_NOT_GEMINI not in text  # a Gemini limit, worded as one
    carol = visitor("personal")
    enter_key(carol, KEY_A)
    assert not generate_button(carol).disabled
    reset = hosting().shared_pause.current().resets_at
    hosting().clock = lambda: reset
    bob.run()
    assert not generate_button(bob).disabled
    assert len(google.requests) == 1


# ----------------------------------------------------------------------------- kill switch


def test_the_kill_switch_stops_shared_generation_only(google, monkeypatch):
    alice = visitor()
    ask(alice, SUGGESTION)  # cached before the switch
    monkeypatch.setenv(limits.ENV_DISABLE_SHARED, "1")
    bob = visitor()
    assert generate_button(bob).disabled
    assert "Live reports with the shared key are switched off" in notices(bob)
    assert access.HOSTING_NOT_GEMINI in notices(bob)
    next(b for b in bob.button if b.label == f"Open cached report: {SUGGESTION_LABEL}").click()
    bob.run()
    assert current_report(bob).summary == current_report(alice).summary
    carol = visitor("personal")
    enter_key(carol, KEY_A)
    ask(carol)
    assert google.requests == [SHARED_KEY, KEY_A]


# ----------------------------------------------------------------------------- cache


def test_a_suggested_question_is_generated_once_and_served_from_cache(google):
    alice = visitor()
    ask(alice, SUGGESTION)
    original = current_report(alice)
    assert original.status == "complete"
    assert alice.session_state.served == {}  # Alice's report is fresh

    bob = visitor()
    ask(bob, SUGGESTION)
    assert google.requests == [SHARED_KEY]  # Bob's made no request
    assert hosting().budget.used == 1
    served = current_report(bob)
    assert served.created_at == original.created_at
    assert served.provenance == original.provenance
    assert served.generation == original.generation
    assert served.validation == original.validation
    assert served.published_evidence == original.published_evidence
    label = next(i.value for i in bob.info if "Served from cache" in i.value)
    assert original.created_at in label and "not regenerated" in label
    exported = json_export(bob)
    assert exported["served_from_cache"]["generated_at"] == original.created_at
    assert "Served from cache" in exported["served_from_cache"]["label"]
    assert exported["created_at"] == original.created_at
    assert markdown_export(bob).startswith("> **Served from cache.")
    assert "served_from_cache" not in json_export(alice)  # fresh exports are unchanged
    assert "Served from cache" not in markdown_export(alice)


def test_own_questions_and_other_settings_are_never_cached(google):
    alice = visitor()
    ask(alice, OWN_QUESTION)
    ask(alice, SUGGESTION + " In K562 only.")  # an edited suggestion is an own question
    bob = visitor()
    ask(bob, OWN_QUESTION)
    ask(bob, SUGGESTION + " In K562 only.")
    carol = visitor(k=8)  # not the approved settings
    ask(carol, SUGGESTION)
    dave = visitor(k=8)
    ask(dave, SUGGESTION)
    assert len(google.requests) == 6 and len(hosting().cache) == 0


def test_personal_key_reports_are_never_cached_or_served_to_others(google):
    alice = visitor("personal")
    enter_key(alice, KEY_A)
    ask(alice, SUGGESTION)
    assert current_report(alice, "personal").status == "complete"
    assert len(hosting().cache) == 0
    bob = visitor()
    ask(bob, SUGGESTION)
    assert google.requests == [KEY_A, SHARED_KEY]  # Bob's came from the shared key
    assert bob.session_state.served == {}
    assert KEY_A not in state_dump(bob) and KEY_A not in page_text(bob)


def test_failed_reports_are_not_cached(google):
    google.answer(SHARED_KEY, 503, body("synthetic", "503-unavailable.json"))
    alice = visitor()
    ask(alice, SUGGESTION)
    assert current_report(alice).status == "llm_error" and len(hosting().cache) == 0


def test_cached_reports_expire_after_24_hours(google):
    alice = visitor()
    ask(alice, SUGGESTION)
    stored = limits.utc_now()
    hosting().clock = lambda: stored + timedelta(hours=24, seconds=1)
    bob = visitor()
    ask(bob, SUGGESTION)
    assert google.requests == [SHARED_KEY, SHARED_KEY]


def test_changing_the_gemini_model_invalidates_the_cache(google, monkeypatch):
    alice = visitor()
    ask(alice, SUGGESTION)
    monkeypatch.setenv("BIOCOPILOT_LLM_MODEL", "gemini-other-model")
    bob = visitor()
    ask(bob, SUGGESTION)
    assert len(google.requests) == 2


def test_changing_the_runtime_retrieval_invalidates_the_cache(google, monkeypatch):
    """Hosted, the index is rebuilt per report: its identity is the retrieval bounds, and
    the index files on disk play no part."""
    from app import hosting_mode

    alice = visitor()
    ask(alice, SUGGESTION)
    monkeypatch.setattr(hosting_mode, "HOSTED_BOUNDS", hosting_mode.RetrievalBounds(max_pages=3))
    bob = visitor()
    ask(bob, SUGGESTION)
    assert len(google.requests) == 2


def test_changing_the_embedding_model_invalidates_the_cache(google, monkeypatch):
    alice = visitor()
    ask(alice, SUGGESTION)
    monkeypatch.setenv("BIOCOPILOT_EMBEDDING_MODEL", "hashing-128")
    bob = visitor()
    ask(bob, SUGGESTION)
    assert len(google.requests) == 2


def test_a_restart_empties_the_cache_and_the_counters(google):
    alice = visitor()
    ask(alice, SUGGESTION)
    assert hosting().budget.used == 1 and len(hosting().cache) == 1
    resources.hosting.clear()  # what a process restart does to in-memory state
    assert hosting().budget.used == 0 and len(hosting().cache) == 0
    bob = visitor()
    ask(bob, SUGGESTION)
    assert len(google.requests) == 2 and bob.session_state.served == {}


def test_two_visitors_pressing_the_same_suggestion_make_one_request(google):
    """The second visitor waits behind the slot, then finds the first one's report."""
    alice, bob = visitor(), visitor()
    ask(alice, SUGGESTION)
    ask(bob, SUGGESTION)
    assert google.requests == [SHARED_KEY]
    assert bob.session_state.served


# ----------------------------------------------------------------------------- review checks


def _payload(summary):
    from src.pipelines.schemas import empty_llm_report
    from tests.test_personal_key import success_payload

    p = success_payload()
    p["candidates"][0]["content"]["parts"][0]["text"] = empty_llm_report(
        summary, "Served by the mocked transport."
    ).model_dump_json()
    return p


def test_a_report_with_a_removed_citation_is_shown_but_not_cached(google):
    google.answer(SHARED_KEY, 200, _payload("Unsupported claim, see PMID 99999999."))
    alice = visitor()
    ask(alice, SUGGESTION)
    shown = current_report(alice)
    assert shown.status == "complete" and shown.validation.issues  # repaired, still shown
    assert "[citation removed]" in shown.summary
    assert len(hosting().cache) == 0
    bob = visitor()
    ask(bob, SUGGESTION)
    assert len(google.requests) == 2 and bob.session_state.served == {}


def test_what_one_session_does_to_a_cached_report_never_reaches_another(google):
    alice = visitor()
    ask(alice, SUGGESTION)
    reference = current_report(alice).model_dump()
    current_report(alice).summary = "edited in Alice's session"
    bob = visitor()
    ask(bob, SUGGESTION)
    bobs = current_report(bob)
    assert bobs.model_dump() == reference
    bobs.summary = "edited in Bob's session"
    bobs.limitations.append("added by Bob")
    bobs.provenance.file_sha256["planted"] = "by Bob"
    carol = visitor()
    ask(carol, SUGGESTION)
    assert current_report(carol).model_dump() == reference
    assert current_report(carol) is not bobs
    assert google.requests == [SHARED_KEY]


def test_cached_json_exports_pass_the_existing_report_schema_validation(google):
    from src.pipelines.schemas import ResearchReport

    alice = visitor()
    ask(alice, SUGGESTION)
    bob = visitor()
    ask(bob, SUGGESTION)
    fresh, cached = json_export(alice), json_export(bob)
    # The validation the repository already applies to saved reports
    # (scripts/export_example_report.py): the label is an extra top-level key, ignored.
    parsed = ResearchReport.model_validate_json(json.dumps(cached))
    assert parsed.model_dump(mode="json") == fresh
    # And the published JSON Schema of the report.
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(cached, ResearchReport.model_json_schema())
    # Removing the label gives back the fresh export exactly.
    assert {k: v for k, v in cached.items() if k != "served_from_cache"} == fresh


def test_the_all_generation_switch_stops_both_keys_but_not_cached_reports(google, monkeypatch):
    alice = visitor()
    ask(alice, SUGGESTION)  # cached before the switch
    monkeypatch.setenv(limits.ENV_DISABLE_ALL, "1")
    bob = visitor()
    assert generate_button(bob).disabled
    assert "New reports are switched off" in notices(bob)
    assert access.HOSTING_NOT_GEMINI in notices(bob)
    next(b for b in bob.button if b.label == f"Open cached report: {SUGGESTION_LABEL}").click()
    bob.run()
    assert current_report(bob).summary == current_report(alice).summary
    carol = visitor("personal")
    enter_key(carol, KEY_A)
    assert generate_button(carol).disabled
    assert "New reports are switched off" in notices(carol)
    assert google.requests == [SHARED_KEY]  # nothing after the switch


def test_the_shared_switch_leaves_personal_keys_working(google, monkeypatch):
    monkeypatch.setenv(limits.ENV_DISABLE_SHARED, "1")
    alice = visitor()
    assert generate_button(alice).disabled
    carol = visitor("personal")
    enter_key(carol, KEY_A)
    ask(carol)
    assert google.requests == [KEY_A]


def test_the_all_generation_switch_stops_a_personal_request_between_attempts(google, monkeypatch):
    """Switched on after the page loaded: the per-attempt guard stops the personal key."""
    carol = visitor("personal")
    enter_key(carol, KEY_A)
    monkeypatch.setattr(
        hosting(),
        "personal_attempt_guard",
        lambda all_off: limits.Hosting.personal_attempt_guard(lambda: True),
    )
    ask(carol)
    assert google.requests == []
    assert (
        "All new report generation was switched off"
        in current_report(carol, "personal").generation.error
    )
    assert hosting().gate.active == 0


def test_a_visitor_can_ask_for_a_fresh_report_instead_of_the_cached_one(google):
    alice = visitor()
    ask(alice, SUGGESTION)
    bob = visitor()
    ask(bob, SUGGESTION, regenerate=True)
    assert google.requests == [SHARED_KEY, SHARED_KEY]
    assert bob.session_state.served == {}  # fresh, so not labelled as cached
    assert bob.session_state.shared_reports_used == 1  # counted like any fresh report
    assert hosting().budget.used == 2
    assert not any("Served from cache" in i.value for i in bob.info)


def test_a_fresh_report_in_place_of_a_cached_one_obeys_the_same_limits(google, monkeypatch):
    alice = visitor()
    ask(alice, SUGGESTION)
    # busy: another generation holds the only slot
    bob = visitor()
    assert hosting().gate.try_acquire()
    ask(bob, SUGGESTION, regenerate=True)
    assert "Another report is being generated right now" in notices(bob)
    hosting().gate.release()
    assert google.requests == [SHARED_KEY]
    # the session allowance: 3 fresh shared reports, then the bypass is unavailable too
    monkeypatch.setenv(limits.ENV_SESSION_SHARED, "1")
    resources.hosting.clear()
    carol = visitor()
    ask(carol, SUGGESTION)  # generated (the restart emptied the cache)
    assert generate_button(carol).disabled
    # the daily budget
    monkeypatch.setenv(limits.ENV_SESSION_SHARED, "3")
    monkeypatch.setenv(limits.ENV_SHARED_DAILY, "0")
    resources.hosting.clear()
    dave = visitor()
    assert generate_button(dave).disabled
    assert len(google.requests) == 2


# ----------------------------------------------------------------------------- Step 6 fixes


def test_the_gemini_request_timeout_reaches_the_http_transport(google):
    ask(visitor())
    assert google.requests == [SHARED_KEY]
    assert google.timeouts[0]["read"] == 300.0  # REQUEST_TIMEOUT_S


def test_a_gemini_timeout_is_one_counted_request_and_frees_the_slot(google):
    google.time_out_next = 1
    alice = visitor()
    ask(alice)
    report = current_report(alice)
    assert report.status == "llm_error" and "timed out" in report.generation.error
    assert google.requests == [SHARED_KEY]  # not retried
    assert hosting().budget.used == 1  # counted once
    assert hosting().gate.active == 0  # the slot was released

    bob = visitor()
    ask(bob)  # the next report runs normally
    assert current_report(bob).status == "complete"
    assert google.requests == [SHARED_KEY, SHARED_KEY]
    assert hosting().budget.used == 2


def _one_query_fails(monkeypatch):
    import requests

    from src.retrieval import europe_pmc
    from tests.test_personal_key import offline_europe_pmc

    def search(query, max_results=25, **kwargs):
        if "knockdown" in query:
            raise requests.ReadTimeout("Read timed out. (read timeout=30.0)")
        return offline_europe_pmc(query, max_results, **kwargs)

    monkeypatch.setattr(europe_pmc, "search", search)


def test_incomplete_retrieval_is_shown_exported_and_never_cached(google, monkeypatch):
    _one_query_fails(monkeypatch)
    alice = visitor()
    ask(alice, SUGGESTION)
    report = current_report(alice)
    assert report.status == "complete" and not report.validation.issues  # otherwise cacheable
    assert report.retrieval.literature_coverage == "incomplete"
    assert any("Incomplete literature coverage: 1 of 4" in w.value for w in alice.warning)
    assert json_export(alice)["retrieval"]["literature_coverage"] == "incomplete"
    assert "Incomplete literature coverage" in markdown_export(alice)
    assert len(hosting().cache) == 0

    bob = visitor()
    ask(bob, SUGGESTION)  # not served from a cache: a new request
    assert google.requests == [SHARED_KEY, SHARED_KEY]
    assert not any("Served from cache" in i.value for i in bob.info)


def test_complete_retrieval_is_still_cached(google):
    alice = visitor()
    ask(alice, SUGGESTION)
    assert current_report(alice).retrieval.literature_coverage == "complete"
    assert len(hosting().cache) == 1
    assert not any("literature coverage" in w.value.lower() for w in alice.warning)
