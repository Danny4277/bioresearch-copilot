# ruff: noqa: F811  (the google fixture is imported from test_personal_key)
"""Local installs are not capped by the hosted shared-key limits; hosted ones still are.

The hosted daily budget and the three-report session allowance protect a hosted
deployment's shared key. On a local install the key in the environment or
``.streamlit/secrets.toml`` is the researcher's own, so neither applies. The administrator
switches, the concurrency slot, provider quota handling, attempt accounting and key-source
provenance apply everywhere.

Same harness as ``test_hosting_app``: the real ``google-genai`` client over a mock transport
that records the key of every outbound request, sockets refused, fabricated keys, an
offline Europe PMC stand-in and the hashing embedder. No live Gemini request is made.
"""

import pytest

from app import access, limits, resources
from tests.test_app import generate_button
from tests.test_hosting_app import OWN_QUESTION, ask, current_report, notices, visitor
from tests.test_personal_key import (  # noqa: F401  (google is a fixture)
    KEY_A,
    SHARED_KEY,
    body,
    enter_key,
    google,
)


@pytest.fixture
def local(google, monkeypatch):
    """The same mocked Gemini endpoint, on a local install with runtime retrieval."""
    monkeypatch.delenv("BIOCOPILOT_HOSTED")
    monkeypatch.setenv("BIOCOPILOT_RETRIEVAL", "runtime")
    return google


def hosting():
    return resources.hosting()


# ----------------------------------------------------------------------------- local


def test_local_generation_is_not_capped_at_three_reports_per_session(local):
    at = visitor()
    for i in range(5):
        ask(at, f"{OWN_QUESTION} ({i})")
        assert current_report(at).status in ("complete", "insufficient_evidence")
    assert len(local.requests) == 5 and set(local.requests) == {SHARED_KEY}
    assert at.session_state.shared_reports_used == 0
    assert not generate_button(at).disabled
    assert "shared-key reports" not in notices(at)


def test_the_hosted_daily_budget_does_not_block_local_generation(local, monkeypatch):
    monkeypatch.setenv(limits.ENV_SHARED_DAILY, "1")
    at = visitor()
    for i in range(3):
        ask(at, f"{OWN_QUESTION} ({i})")
    assert len(local.requests) == 3
    assert hosting().budget.used == 0  # nothing charged to a budget that does not apply
    assert "daily budget" not in notices(at)


def test_local_reports_record_the_local_key_source(local):
    at = visitor()
    ask(at)
    report = current_report(at)
    assert report.generation.settings["key_source"] == "local_environment"
    assert SHARED_KEY not in report.model_dump_json()


def test_local_wording_names_the_researchers_own_key_and_possible_charges(local):
    at = visitor()
    sidebar = " ".join(c.value for c in at.sidebar.caption)
    assert f"{access.LOCAL_KEY_SOURCE}: detected" in sidebar
    assert "Shared key today" not in sidebar and "(shared)" not in sidebar
    info = " ".join(i.value for i in at.info)
    assert "your own Gemini API key" in info and "may incur charges" in info
    assert "no daily or per-session cap" in info


@pytest.mark.parametrize(
    "switch, blocked_title",
    [
        (limits.ENV_DISABLE_SHARED, "Live reports with the configured key are switched off"),
        (limits.ENV_DISABLE_ALL, "New reports are switched off"),
    ],
)
def test_local_kill_switches_stop_the_configured_key(local, monkeypatch, switch, blocked_title):
    monkeypatch.setenv(switch, "1")
    at = visitor()
    assert generate_button(at).disabled
    text = notices(at)
    assert blocked_title in text and switch in text
    assert access.HOSTING_NOT_GEMINI not in text  # no shared capacity locally
    assert local.requests == []


def test_local_all_generation_switch_also_stops_personal_keys(local, monkeypatch):
    monkeypatch.setenv(limits.ENV_DISABLE_ALL, "1")
    at = visitor("personal")
    enter_key(at, KEY_A)
    assert generate_button(at).disabled
    assert local.requests == []


def test_local_shared_switch_leaves_personal_keys_working(local, monkeypatch):
    monkeypatch.setenv(limits.ENV_DISABLE_SHARED, "1")
    at = visitor("personal")
    enter_key(at, KEY_A)
    ask(at)
    assert local.requests == [KEY_A]


def test_a_switch_turned_on_mid_request_still_stops_the_local_attempt(local, monkeypatch):
    """The per-attempt guard checks the switches locally too (no budget is reserved)."""
    guard = hosting().shared_attempt_guard
    seen = []

    def switched_on(shared_off, all_off=lambda: False, count_budget=True):
        seen.append(count_budget)
        return guard(lambda: True, all_off, count_budget)

    monkeypatch.setattr(hosting(), "shared_attempt_guard", switched_on)
    at = visitor()
    ask(at)
    assert seen == [False]
    assert local.requests == []
    assert "switched off" in current_report(at).generation.error
    assert hosting().gate.active == 0


def test_a_local_provider_daily_quota_error_pauses_without_a_hosted_limit(local):
    local.answer(SHARED_KEY, 429, body("synthetic", "429-daily-quota-failure.json"))
    at = visitor()
    ask(at)
    report = current_report(at)
    assert report.status == "llm_error"
    assert report.generation.settings["key_source"] == "local_environment"
    assert len(local.requests) == 1  # one attempt, counted, no retry of a daily quota
    assert hosting().budget.used == 0
    assert hosting().shared_pause.current() is not None  # the provider's quota, honoured
    assert generate_button(at).disabled
    text = notices(at)
    assert access.HOSTING_NOT_GEMINI not in text
    assert SHARED_KEY not in text  # paused: Generate cannot be pressed, nothing re-sent


def test_a_local_transient_error_is_retried_within_bounds(local):
    local.answer(SHARED_KEY, 503, body("synthetic", "503-unavailable.json"))
    at = visitor()
    ask(at)
    from src.models.llm import GeminiProvider

    bound = GeminiProvider.__init__.__kwdefaults__["max_retries"] + 1
    assert len(local.requests) == bound == 4  # bounded retries, each one an attempt
    assert hosting().budget.used == 0
    assert hosting().gate.active == 0


def test_the_concurrency_slot_still_applies_locally(local):
    alice = visitor()
    with hosting().gate.slot() as got:
        assert got
        ask(alice)
    assert local.requests == []
    assert "Another report is being generated" in notices(alice)


# ----------------------------------------------------------------------------- hosted unchanged


def test_hosted_session_allowance_is_unchanged(google):
    at = visitor(k=8)
    for i in range(3):
        ask(at, f"{OWN_QUESTION} ({i})")
    assert generate_button(at).disabled
    assert "You have used this session's 3 shared-key reports" in notices(at)
    assert len(google.requests) == 3


def test_hosted_daily_budget_is_unchanged(google, monkeypatch):
    monkeypatch.setenv(limits.ENV_SHARED_DAILY, "1")
    alice = visitor(k=8)
    ask(alice)
    assert hosting().budget.used == 1
    bob = visitor(k=8)
    assert generate_button(bob).disabled
    assert "daily budget for the shared key is used up" in notices(bob)
    assert len(google.requests) == 1


@pytest.mark.parametrize(
    "switch, title",
    [
        (limits.ENV_DISABLE_SHARED, "Live reports with the shared key are switched off"),
        (limits.ENV_DISABLE_ALL, "New reports are switched off"),
    ],
)
def test_hosted_kill_switches_are_unchanged(google, monkeypatch, switch, title):
    monkeypatch.setenv(switch, "1")
    at = visitor()
    assert generate_button(at).disabled
    assert title in notices(at) and access.HOSTING_NOT_GEMINI in notices(at)
    assert google.requests == []


def test_hosted_shared_label_in_the_sidebar(google):
    at = visitor()
    sidebar = " ".join(c.value for c in at.sidebar.caption)
    assert "Server API key (shared): detected" in sidebar and "Shared key today" in sidebar
    assert not any("may incur charges" in i.value for i in at.info)
