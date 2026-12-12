# ruff: noqa: F811  (the google fixture is imported from test_personal_key)
"""Terms of use on hosted deployments, and the public historical-example-only configuration.

Offline, with the same harness as ``test_hosting_app``: the real ``google-genai`` client over
a mock transport that records the key of every outbound request, sockets refused. A hosted
session must accept TERMS_OF_USE.md before its first live report; the check is made on the
server before any cache lookup, limit, slot or request. A local install is not gated.
"""

import pytest

from app import access, limits, resources, terms
from tests.test_app import app_test, generate_button, hashing_index, question_box, widget  # noqa: F401
from tests.test_hosting_app import OWN_QUESTION, SUGGESTION, hosting, notices, visitor
from tests.test_personal_key import (  # noqa: F401  (google is a fixture)
    KEY_A,
    SHARED_KEY,
    enter_key,
    google,
)


def press_generate_without_accepting(at, question=OWN_QUESTION):
    question_box(at).set_value(question)
    generate_button(at, accept_terms=False).click().run()
    assert not at.exception


def terms_box(at):
    return [c for c in at.checkbox if c.key == terms.WIDGET_KEY]


# ----------------------------------------------------------------------------- the document


def test_the_terms_document_carries_the_required_provisions():
    text = terms.text()
    assert terms.version_in_file() == terms.VERSION
    # Gemma: the use restrictions as a provision governing use, and the terms themselves.
    assert "https://gemma.ai/resources/terms/" in text
    assert "https://gemma.ai/resources/prohibited-use/" in text
    assert "incorporated into these terms by reference" in text
    assert "in violation of applicable laws and regulations" in text
    assert "EmbeddingGemma" in text
    # Gemini API: audience, data use, regions, no sensitive input.
    assert "adults aged 18 or over" in text and "professional or academic research" in text
    assert "https://aistudio.google.com/docs/terms" in text
    assert "human reviewers" in text
    assert "European Economic Area, Switzerland or the United Kingdom" in text
    assert "There is no public hosted deployment offering live reports." in text
    assert "install and run with\n  your own credentials" in text
    for word in ("personal information", "patient", "confidential", "unpublished"):
        assert word in text
    # Non-clinical use and literature rights.
    assert "Not for clinical use" in text and "medical advice" in text
    assert "copyright holders" in text


# ----------------------------------------------------------------------------- the gate


@pytest.mark.parametrize("mode", ["live", "personal"])
def test_a_hosted_report_needs_the_terms_accepted_first_and_nothing_is_sent(google, mode):
    alice = visitor(mode)
    if mode == "personal":
        enter_key(alice, KEY_A)
    assert terms_box(alice) and not terms_box(alice)[0].value
    budget_before = hosting().budget.remaining
    press_generate_without_accepting(alice)
    assert terms.NOT_ACCEPTED in notices(alice)
    assert google.requests == []
    assert alice.session_state.shared_reports_used == 0
    assert hosting().budget.remaining == budget_before and hosting().gate.active == 0
    assert not alice.session_state.reports and not alice.tabs

    terms_box(alice)[0].check()
    alice.run()
    assert alice.session_state[terms.STATE_KEY] == terms.VERSION
    press_generate_without_accepting(alice)  # already accepted: goes ahead
    assert google.requests == [KEY_A if mode == "personal" else SHARED_KEY]
    assert terms.NOT_ACCEPTED not in notices(alice)


def test_a_cached_suggested_report_is_also_behind_the_terms(google):
    alice = visitor()
    question_box(alice).set_value(SUGGESTION)
    generate_button(alice).click().run()  # accepts, generates and caches
    assert google.requests == [SHARED_KEY]
    bob = visitor()
    press_generate_without_accepting(bob, SUGGESTION)
    assert terms.NOT_ACCEPTED in notices(bob)
    assert not bob.session_state.served and not bob.tabs


def test_acceptance_lasts_for_the_session_and_each_new_session_asks_again(google):
    alice = visitor()
    terms_box(alice)[0].check()
    alice.run()
    widget(alice, "radio", "mode").set_value("example").run()  # the box is not drawn here
    widget(alice, "radio", "mode").set_value("live").run()
    assert terms_box(alice)[0].value  # re-drawn ticked from the session's answer
    press_generate_without_accepting(alice)
    assert google.requests == [SHARED_KEY]

    bob = visitor()
    assert not terms_box(bob)[0].value
    press_generate_without_accepting(bob)
    assert terms.NOT_ACCEPTED in notices(bob) and google.requests == [SHARED_KEY]


def test_unticking_withdraws_acceptance(google):
    alice = visitor()
    terms_box(alice)[0].check()
    alice.run()
    terms_box(alice)[0].uncheck()
    alice.run()
    press_generate_without_accepting(alice)
    assert terms.NOT_ACCEPTED in notices(alice) and google.requests == []


def test_a_new_terms_version_asks_again():
    state = {terms.STATE_KEY: "2026-01-01"}
    assert not terms.accepted(state) and not terms.may_generate(state, hosted=True)
    terms.record(state, True)
    assert terms.accepted(state) and state[terms.STATE_KEY] == terms.VERSION
    terms.record(state, False)
    assert terms.STATE_KEY not in state


def test_a_local_install_is_not_gated(app_test, monkeypatch, hashing_index):
    monkeypatch.delenv("BIOCOPILOT_HOSTED", raising=False)
    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "mock")
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(hashing_index))
    at = app_test()
    at.query_params["mode"] = "live"
    at.run()
    assert not terms_box(at)
    assert terms.may_generate({}, hosted=False)
    widget(at, "toggle", "fetch").set_value(False).run()
    press_generate_without_accepting(at)
    assert at.session_state.generation_count == 1 and at.tabs


@pytest.mark.parametrize("hosted", [True, False])
def test_the_terms_are_readable_on_every_page(app_test, monkeypatch, hosted):
    if hosted:
        monkeypatch.setenv("BIOCOPILOT_HOSTED", "1")
    else:
        monkeypatch.delenv("BIOCOPILOT_HOSTED", raising=False)
    at = app_test()
    at.run()  # historical example
    assert not at.exception
    assert "Terms of use" in [e.label for e in at.expander]
    page = " ".join(m.value for m in at.markdown)
    assert "Gemma use restrictions" in page and "https://gemma.ai/resources/prohibited-use/" in page
    assert "adults aged 18 or over" in page


# ----------------------------------------------------------------------------- public config


def public_configuration(monkeypatch, keys: bool):
    """The recommended public launch: hosted, historical example only."""
    monkeypatch.setenv(limits.ENV_DISABLE_ALL, "1")
    monkeypatch.setenv(limits.ENV_DISABLE_SHARED, "1")
    if not keys:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("HF_TOKEN", raising=False)

    def no_model(*args, **kwargs):
        raise AssertionError("the public configuration must not load EmbeddingGemma")

    monkeypatch.setattr(resources, "embedder", no_model)


@pytest.mark.parametrize("keys", [True, False])
def test_the_public_configuration_offers_the_example_only(google, monkeypatch, keys):
    public_configuration(monkeypatch, keys)
    reader = visitor("example")
    assert [t.label for t in reader.tabs] == ["Report", "Publications", "Prediction", "Provenance"]
    assert reader.get("download_button")

    for mode in ("live", "personal"):
        at = visitor(mode)
        if mode == "personal":
            enter_key(at, KEY_A)
        assert generate_button(at, accept_terms=False).disabled
        assert not terms_box(at)  # nothing to accept: no generation is offered
        assert "New reports are switched off" in notices(at)
        assert access.HOSTING_NOT_GEMINI in notices(at)
        # A browser cannot press it; the per-attempt guards behind it are covered in
        # test_hosting_app (the switch is re-read before every request).
        assert not at.session_state.reports and not at.tabs
    assert google.requests == []
    assert hosting().budget.remaining == hosting().budget.limit
    assert hosting().gate.active == 0
