"""Access modes and the failure experience. Offline: no key, no network, no Gemini.

The notice tests pin the wording rules on pure functions; the app tests drive the real
Streamlit script with a GeminiProvider whose fake client raises the fixture errors, so the
classification the user sees is the one the provider actually produced.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app import access
from src.models.api_errors import ApiFailure, classify
from src.models.llm import GeminiProvider, LLMError
from tests.test_app import APP, generate_button, question_box, widget
from tests.test_error_leaks import CANARIES, LeakyAPIError
from tests.test_llm import FakeModels

FIXTURES = Path(__file__).parent / "fixtures" / "gemini_errors"
PACIFIC = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 12, 6, 15, 30, tzinfo=PACIFIC)


class APIError(Exception):
    def __init__(self, body):
        error = body["error"]
        super().__init__(error.get("message", ""))
        self.code = error["code"]
        self.details = body


def fixture_error(kind, name):
    return APIError(json.loads((FIXTURES / kind / name).read_text(encoding="utf-8")))


def failure(kind, name):
    return classify(fixture_error(kind, name), now=NOW)


def text(notice):
    return " ".join(
        t
        for t in (
            notice.title,
            notice.body,
            notice.retry_text,
            notice.reset_text,
            notice.local_reset_text,
            notice.caveat,
        )
        if t
    )


# ----------------------------------------------------------------------------- modes


def test_four_modes_all_available():
    assert access.MODE_IDS == ("example", "live", "personal", "local")
    assert all(m.available for m in access.MODES)
    assert access.mode_label("personal", hosted=False) == "Personal API key"
    assert "coming soon" not in access.mode_label("personal", hosted=True).lower()


def test_hosted_flag_labels_the_live_mode_as_the_shared_key():
    assert access.mode_label("live", hosted=True) == "Live report (shared free-tier key)"
    assert access.mode_label("live", hosted=False) == "Live report (Gemini)"
    assert access.is_hosted({"BIOCOPILOT_HOSTED": "1"})
    assert access.is_hosted({"BIOCOPILOT_HOSTED": "true"})
    assert not access.is_hosted({}) and not access.is_hosted({"BIOCOPILOT_HOSTED": "0"})


def test_unknown_mode_params_fall_back_to_the_example():
    assert access.mode_from_param("local") == "local"
    assert access.mode_from_param("admin") == "example"
    assert access.mode_from_param(None) == "example"


def test_alternatives_always_offer_the_four_ways_in():
    alts = access.alternatives(hosted=True)
    urls = {a.url for a in alts if a.url}
    assert access.AI_STUDIO_KEY_URL in urls and access.QUICKSTART_URL in urls
    assert any(a.action == "example" for a in alts)
    personal = [a for a in alts if "own key" in a.label]
    assert personal and personal[0].action == "personal" and personal[0].url is None
    create = [a for a in alts if a.url == access.AI_STUDIO_KEY_URL]
    assert create[0].label == "Create a Gemini API key"  # a key is not promised to be free


def test_a_failed_personal_key_is_never_pointed_at_the_shared_key():
    alts = access.alternatives(hosted=True, mode="personal")
    assert not any(a.action in ("personal", "live") for a in alts)
    assert not any("shared" in (a.label + a.detail).lower() for a in alts)


def test_links_point_where_they_say():
    assert access.AI_STUDIO_KEY_URL == "https://aistudio.google.com/apikey"
    assert access.QUICKSTART_URL.endswith("/bioresearch-copilot#quickstart")
    readme = Path("README.md").read_text(encoding="utf-8")
    assert "\n## Quickstart\n" in readme  # the anchor exists


# ----------------------------------------------------------------------------- notices


def test_daily_notice_shows_the_pacific_reset_and_local_equivalent():
    f = failure("synthetic", "429-daily-quota-failure.json")
    notice = access.quota_notice(f, hosted=True, browser_tz="Europe/Berlin")
    assert notice.kind == "daily_quota" and notice.blocks_until == f.resets_at
    assert "shared free-tier" in notice.title
    assert notice.reset_text == "Next scheduled reset: Mon 7 Dec 2026, 00:00 PST (08:00 UTC)."
    assert notice.local_reset_text == (
        "In your time zone (Europe/Berlin) that is Mon 7 Dec 2026, 09:00 CET."
    )
    assert "not guaranteed" in notice.caveat
    assert notice.retry_text is None


@pytest.mark.parametrize("tz", [None, "", "Not/AZone"])
def test_daily_notice_without_a_usable_browser_zone_says_so(tz):
    f = failure("synthetic", "429-daily-quota-failure.json")
    notice = access.quota_notice(f, hosted=False, browser_tz=tz)
    assert "could not be determined" in notice.local_reset_text
    assert "your key's project" in notice.title


def test_daily_notice_without_a_computable_reset_shows_none():
    f = ApiFailure(kind="daily_quota", message="m", resets_at=None)
    notice = access.quota_notice(f, hosted=True)
    assert notice.reset_text is None and notice.blocks_until is None
    assert "could not be computed" in notice.body


def test_rate_limit_notice_states_the_servers_delay():
    f = failure("synthetic", "429-per-minute-with-retry-info.json")
    notice = access.quota_notice(f, hosted=True)
    assert notice.retry_text == "Gemini asked to wait 39 seconds before trying again."
    assert notice.reset_text is None and notice.blocks_until is None
    assert "midnight" not in text(notice).lower()


def test_rate_limit_without_a_delay_invents_none():
    f = ApiFailure(kind="rate_limit", message="m", retryable=True, retry_after=None)
    notice = access.quota_notice(f, hosted=True)
    assert notice.retry_text == "Gemini did not say how long to wait, so no retry time is shown."
    assert not re.search(r"\d", text(notice))


def test_unknown_quota_notice_has_no_time_of_any_kind():
    f = failure("synthetic", "429-bare.json")
    notice = access.quota_notice(f, hosted=True, browser_tz="Europe/Berlin")
    assert notice.kind == "quota_unknown"
    assert notice.retry_text is None and notice.reset_text is None
    assert notice.local_reset_text is None and notice.blocks_until is None
    body = text(notice).lower()
    assert "midnight" not in body and not re.search(r"\d", body)


def test_auth_notice_differs_for_hosted_and_local():
    f = failure("real", "400-api-key-invalid.json")
    hosted = access.quota_notice(f, hosted=True)
    local = access.quota_notice(f, hosted=False)
    assert hosted.kind == local.kind == "auth" and hosted.severity == "error"
    assert "app's setup" in hosted.body and "GEMINI_API_KEY" not in hosted.body
    assert "GEMINI_API_KEY" in local.body
    assert hosted.reset_text is None and hosted.retry_text is None


@pytest.mark.parametrize(
    "kind,name,expected",
    [
        ("real", "403-permission-denied-no-key.json", "permission"),
        ("synthetic", "402-billing.json", "billing"),
        ("synthetic", "503-unavailable.json", "server"),
    ],
)
def test_other_failures_get_a_fixed_title_and_no_time(kind, name, expected):
    notice = access.quota_notice(failure(kind, name), hosted=True)
    assert notice.kind == expected
    assert notice.reset_text is None and notice.retry_text is None


def test_only_daily_quota_ever_produces_reset_text():
    for kind in ("rate_limit", "quota_unknown", "auth", "permission", "billing", "server"):
        f = ApiFailure(kind=kind, message="m", resets_at=NOW, retry_after=None)
        assert access.quota_notice(f, hosted=True).reset_text is None


def test_notices_never_read_the_upstream_detail():
    leaky = classify(LeakyAPIError(429, "daily"), now=NOW)
    assert leaky.detail  # there is something to leak
    for hosted in (True, False):
        notice = access.quota_notice(leaky, hosted=hosted, browser_tz="UTC")
        for canary in CANARIES:
            assert canary not in text(notice)


def test_non_api_errors_show_the_allowlisted_message():
    notice = access.quota_notice(None, hosted=True, message="Gemini returned an empty response")
    assert notice.title == "The report could not be generated"
    assert notice.body == "Gemini returned an empty response"


def test_blocked_until_the_reset_and_not_after():
    reset = NOW + timedelta(hours=8)
    assert access.blocked(reset, now=NOW)
    assert not access.blocked(reset, now=reset)
    assert not access.blocked(None)


def test_failure_recorder_keeps_the_classification_and_reraises():
    inner = GeminiProvider(
        "m",
        client=SimpleNamespace(models=FakeModels([fixture_error("synthetic", "429-bare.json")])),
        sleep=lambda s: None,
        max_retries=0,
    )
    recorder = access.FailureRecorder(inner)
    assert recorder.name == "gemini" and recorder.model_id == "m"
    with pytest.raises(LLMError):
        recorder.generate_json(system="s", prompt="p", schema={})
    assert recorder.failure.kind == "quota_unknown"
    assert recorder.error_message.startswith("Gemini API error 429: ")


def test_personal_mode_discloses_transmission_terms_and_billing():
    d = access.PERSONAL_DISCLOSURE
    assert "transmitted to the server hosting this app" in d
    assert "Google's Gemini API data-use terms" in d
    assert "responsible for your own project's billing configuration and any costs" in d
    assert "never logged, written to disk, cached across sessions" in d
    assert access.AI_STUDIO_KEY_URL in access.PERSONAL_KEY_STEPS
    assert access.GEMINI_TERMS_URL == "https://aistudio.google.com/docs/terms"


# ----------------------------------------------------------------------------- the app


@pytest.fixture
def app_test():
    from streamlit.testing.v1 import AppTest

    return lambda: AppTest.from_file(APP, default_timeout=60)


def all_text(at) -> str:
    parts = []
    for kind in ("markdown", "caption", "info", "warning", "error", "success", "code", "text"):
        parts += [str(getattr(e, "value", "")) for e in at.get(kind)]
    parts += [str(b.label) for b in at.get("button")]
    return "\n".join(parts)


def test_personal_mode_offers_no_field_when_the_server_cannot_complete_a_report(
    app_test, monkeypatch, tmp_path
):
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(tmp_path / "no-index"))
    at = app_test()
    at.query_params["mode"] = "personal"
    at.run()
    assert not at.exception
    assert any("cannot complete a live report" in w.value for w in at.warning)
    assert not at.text_input  # Plan C: no field when a report cannot be completed
    assert not at.tabs


def test_local_mode_shows_the_quickstart(app_test, monkeypatch):
    at = app_test()
    at.query_params["mode"] = "local"
    at.run()
    assert not at.exception
    codes = [c.value for c in at.code]
    assert any("verify_offline.py" in c for c in codes)
    assert any("export GEMINI_API_KEY=..." in c for c in codes)
    assert access.QUICKSTART_URL in all_text(at)
    assert at.session_state.generation_count == 0


def test_the_in_app_alternatives_switch_mode(app_test, monkeypatch, hashing_index):
    error = fixture_error("synthetic", "429-bare.json")
    at, models = failing_live_app(app_test, monkeypatch, hashing_index, error)
    next(b for b in at.button if b.label == "Use your own key in this app").click().run()
    assert not at.exception
    assert at.session_state.mode == "personal"
    at.session_state.mode = "live"
    at.run()
    next(b for b in at.button if b.label == "Open the historical example").click().run()
    assert at.session_state.mode == "example"
    assert [t.label for t in at.tabs] == ["Report", "Publications", "Prediction", "Provenance"]
    assert len(models.calls) == 1  # switching never sends anything


def failing_live_app(app_test, monkeypatch, hashing_index, error, hosted=True):
    """The live mode with a provider whose every call raises ``error``."""
    from app import resources

    monkeypatch.setenv("BIOCOPILOT_LLM_PROVIDER", "mock")  # ready without a real key
    monkeypatch.setenv("BIOCOPILOT_INDEX", str(hashing_index))
    if hosted:
        from src.retrieval import europe_pmc
        from tests.test_personal_key import offline_europe_pmc

        monkeypatch.setenv("BIOCOPILOT_HOSTED", "1")
        # hosted: a runtime index from an offline stand-in for Europe PMC
        monkeypatch.setenv("BIOCOPILOT_EMBEDDING_MODEL", "hashing-256")
        monkeypatch.setattr(europe_pmc, "search", offline_europe_pmc)
    models = FakeModels([error] * 10)
    provider = GeminiProvider(
        "gemini-3.8-flash",
        client=SimpleNamespace(models=models),
        sleep=lambda s: None,
        max_retries=0,
    )
    monkeypatch.setattr(resources, "provider", lambda name, model: provider)
    at = app_test()
    at.query_params["mode"] = "live"
    at.run()
    if not hosted:
        widget(at, "toggle", "fetch").set_value(False).run()  # no Europe PMC (offline)
    question_box(at).set_value("Does MYC knockdown change erythroid genes?")
    generate_button(at).click().run()
    assert not at.exception
    return at, models


@pytest.fixture
def hashing_index(tmp_path):
    from src.models.embeddings import HashingEmbedder
    from src.retrieval.europe_pmc import Paper
    from src.retrieval.vector_store import VectorStore

    embedder = HashingEmbedder(256)
    store = VectorStore(embedder.model_id, embedder.dim)
    store.add_papers(
        [
            Paper(
                id=str(i),
                source="MED",
                pmid=str(i),
                title=f"MYC and K562 study {i}",
                abstract=f"MYC knockdown in K562 cells altered erythroid genes, study {i}.",
            )
            for i in range(1, 6)
        ],
        embedder,
    )
    store.save(tmp_path)
    return tmp_path


def test_daily_exhaustion_shows_the_reset_and_pauses_generation(
    app_test, monkeypatch, hashing_index
):
    error = fixture_error("synthetic", "429-daily-quota-failure.json")
    at, models = failing_live_app(app_test, monkeypatch, hashing_index, error)
    assert len(models.calls) == 1  # never retried
    warning = " ".join(w.value for w in at.warning)
    assert "Today's shared free-tier Gemini quota is used up" in warning
    assert "Next scheduled reset:" in warning and "midnight Pacific Time" in warning
    assert any("not guaranteed" in c.value for c in at.caption)
    assert generate_button(at).disabled  # paused for this session
    assert all(b.disabled for b in at.get("button") if (b.key or "").startswith("suggest_"))
    page = all_text(at)
    assert access.AI_STUDIO_KEY_URL in page and access.QUICKSTART_URL in page
    assert "Use your own key in this app" in page

    at.run()  # still paused on a rerun, and the report's own panel is not duplicated
    assert generate_button(at).disabled
    assert sum("Next scheduled reset" in w.value for w in at.warning) == 1


def test_rate_limit_shows_the_stated_delay_and_does_not_pause(app_test, monkeypatch, hashing_index):
    error = fixture_error("synthetic", "429-per-minute-with-retry-info.json")
    at, _ = failing_live_app(app_test, monkeypatch, hashing_index, error)
    warning = " ".join(w.value for w in at.warning)
    assert "this limit is temporary" in warning
    assert "Gemini asked to wait 39 seconds before trying again." in warning
    assert "Next scheduled reset" not in warning and "midnight" not in warning
    assert not generate_button(at).disabled


def test_unknown_quota_error_shows_no_time(app_test, monkeypatch, hashing_index):
    error = fixture_error("synthetic", "429-bare.json")
    at, _ = failing_live_app(app_test, monkeypatch, hashing_index, error)
    warning = " ".join(w.value for w in at.warning)
    assert "could not be identified" in warning
    assert "Next scheduled reset" not in warning and "asked to wait" not in warning
    assert not generate_button(at).disabled


def test_auth_failure_on_the_hosted_app_blames_the_setup(app_test, monkeypatch, hashing_index):
    error = fixture_error("real", "400-api-key-invalid.json")
    at, models = failing_live_app(app_test, monkeypatch, hashing_index, error)
    assert len(models.calls) == 1
    errors = " ".join(e.value for e in at.error)
    assert "The Gemini API key was rejected" in errors and "app's setup" in errors


def test_auth_failure_locally_points_at_the_environment(app_test, monkeypatch, hashing_index):
    error = fixture_error("real", "400-api-key-invalid.json")
    at, _ = failing_live_app(app_test, monkeypatch, hashing_index, error, hosted=False)
    assert any("GEMINI_API_KEY" in e.value for e in at.error)


def test_no_canary_reaches_the_page(app_test, monkeypatch, hashing_index):
    at, _ = failing_live_app(app_test, monkeypatch, hashing_index, LeakyAPIError(429, "daily"))
    page = all_text(at)
    for canary in CANARIES:
        assert canary not in page


def shared_pause():
    """The process-wide shared-key pause (Step 4: every session sees the same one)."""
    from app import resources

    return resources.hosting().shared_pause.current()


def expire(at, seconds_after=1):
    """Move the process clock past the shared pause's reset, as midnight Pacific would."""
    from app import resources

    reset = shared_pause().resets_at
    resources.hosting().clock = lambda: reset + timedelta(seconds=seconds_after)


def daily_paused_app(app_test, monkeypatch, hashing_index):
    error = fixture_error("synthetic", "429-daily-quota-failure.json")
    at, models = failing_live_app(app_test, monkeypatch, hashing_index, error)
    assert generate_button(at).disabled
    return at, models


def switch(at, mode):
    widget(at, "radio", "mode").set_value(mode).run()
    assert not at.exception


def test_the_daily_pause_ends_at_the_reset(app_test, monkeypatch, hashing_index):
    at, _ = daily_paused_app(app_test, monkeypatch, hashing_index)
    expire(at)
    at.run()  # any interaction re-evaluates it
    assert not generate_button(at).disabled
    assert shared_pause() is None  # dropped, not merely ignored


def test_the_pause_lasts_exactly_until_the_scheduled_pacific_reset(
    app_test, monkeypatch, hashing_index
):
    at, _ = daily_paused_app(app_test, monkeypatch, hashing_index)
    failure = shared_pause()
    pacific = failure.resets_at.astimezone(PACIFIC)
    assert (pacific.hour, pacific.minute, pacific.second) == (0, 0, 0)
    assert timedelta(0) < failure.resets_at - datetime.now(timezone.utc) <= timedelta(hours=25)


def test_the_pause_covers_only_the_mode_whose_quota_ran_out():
    assert access.scope_for("live") == access.SHARED
    assert access.scope_for("personal") == access.PERSONAL_SCOPE != access.SHARED
    for mode in ("example", "local"):
        assert access.scope_for(mode) is None  # never calls Gemini, never paused
    daily = failure("synthetic", "429-daily-quota-failure.json")
    pauses = {access.SHARED: access.pause_for(daily, "k")}
    assert access.active_pause(pauses, access.SHARED, now=NOW) is not None
    assert access.active_pause(pauses, access.PERSONAL_SCOPE, now=NOW) is None
    assert access.active_pause(pauses, None, now=NOW) is None


@pytest.mark.parametrize(
    "kind,name",
    [
        ("synthetic", "429-per-minute-with-retry-info.json"),
        ("synthetic", "429-bare.json"),
        ("synthetic", "429-malformed-details.json"),
        ("synthetic", "429-leaky-message.json"),
        ("synthetic", "503-unavailable.json"),
        ("synthetic", "402-billing.json"),
        ("real", "400-api-key-invalid.json"),
        ("real", "403-permission-denied-no-key.json"),
    ],
)
def test_only_established_daily_exhaustion_creates_a_pause(kind, name):
    assert access.pause_for(failure(kind, name), "k") is None
    assert access.pause_for(None, "k") is None
    assert access.pause_for(failure("synthetic", "429-daily-quota-failure.json"), "k")


@pytest.mark.parametrize(
    "name", ["429-per-minute-with-retry-info.json", "429-bare.json", "429-malformed-details.json"]
)
def test_temporary_and_unknown_quota_failures_never_pause_the_app(
    app_test, monkeypatch, hashing_index, name
):
    at, _ = failing_live_app(app_test, monkeypatch, hashing_index, fixture_error("synthetic", name))
    assert not at.session_state.pauses and shared_pause() is None
    assert not generate_button(at).disabled
    at.run()
    assert not generate_button(at).disabled


def test_while_paused_the_report_downloads_example_and_install_stay_available(
    app_test, monkeypatch, hashing_index
):
    at, models = daily_paused_app(app_test, monkeypatch, hashing_index)
    # The failed report itself is still shown, with its tabs and both downloads.
    assert [t.label for t in at.tabs] == ["Report", "Publications", "Prediction", "Provenance"]
    assert len(at.get("download_button")) == 2
    switch(at, "example")
    assert [t.label for t in at.tabs] == ["Report", "Publications", "Prediction", "Provenance"]
    assert len(at.get("download_button")) == 2
    assert not any("quota is used up" in w.value for w in at.warning)
    switch(at, "local")
    assert any("verify_offline.py" in c.value for c in at.code)
    switch(at, "personal")  # a different quota scope: its own key form, not the pause
    assert any(t.label == "Your Gemini API key" for t in at.text_input)
    assert not any("quota is used up" in w.value for w in at.warning)
    assert len(models.calls) == 1  # none of that called Gemini


def test_switching_modes_neither_clears_nor_extends_the_pause(app_test, monkeypatch, hashing_index):
    at, _ = daily_paused_app(app_test, monkeypatch, hashing_index)
    before = shared_pause()
    for mode in ("example", "personal", "local", "live", "example", "live"):
        switch(at, mode)
        assert shared_pause() == before
    assert generate_button(at).disabled

    # A reset that passes while the visitor is in another mode ends the pause on return.
    switch(at, "example")
    expire(at)
    switch(at, "live")
    assert not generate_button(at).disabled
    assert shared_pause() is None


def test_a_cleared_report_list_keeps_the_pause_and_its_notice(app_test, monkeypatch, hashing_index):
    at, _ = daily_paused_app(app_test, monkeypatch, hashing_index)
    next(b for b in at.button if b.key == "clear_reports").click().run()
    assert not at.exception
    assert generate_button(at).disabled
    assert sum("Next scheduled reset" in w.value for w in at.warning) == 1


def test_hosted_mode_cards_describe_the_shared_key_not_a_local_setup():
    from app import content

    hosted = {c.title: c for c in content.mode_cards(hosted=True)}
    local = {c.title: c for c in content.mode_cards(hosted=False)}
    assert "Live report (shared free-tier key)" in hosted
    assert "GEMINI_API_KEY" not in hosted["Live report (shared free-tier key)"].needs
    assert "can run out" in hosted["Live report (shared free-tier key)"].needs
    assert "GEMINI_API_KEY" in local["Live report (Gemini)"].needs
    assert len(hosted) == len(local) == 4


def test_focused_modes_put_their_panel_before_the_onboarding(app_test, monkeypatch):
    at = app_test()
    at.query_params["mode"] = "local"
    at.run()
    assert not at.exception
    assert [h.value for h in at.subheader][0] == "Install locally"
    assert not any("Checked citations and quotations" in m.value for m in at.markdown)


def test_rate_limit_claims_not_daily_only_when_a_quota_was_named():
    named = access.quota_notice(
        failure("synthetic", "429-per-minute-with-retry-info.json"), hosted=True
    )
    assert "not the daily quota" in named.body
    delay_only = ApiFailure(kind="rate_limit", message="m", retryable=True, retry_after=5.0)
    notice = access.quota_notice(delay_only, hosted=True)
    assert "not the daily quota" not in notice.body
    assert "did not say which limit" in notice.body
