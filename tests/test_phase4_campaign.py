"""Failure-mode tests for the durable campaign ledger (harness defects L1-L3).

Every test drives the real ledger on a real temporary directory. **None touches a live
API**: the only providers are ``MockLLMProvider`` and local fakes.

The cases here are the ones that matter for money: a restarted process must not hand budget
back, an interrupted attempt must stay charged, two processes must not spend the same
budget, and a wrong-model response must not be followed by a retry.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


campaign_mod = _load("phase4_campaign")
Campaign = campaign_mod.Campaign
LedgeredProvider = campaign_mod.LedgeredProvider
BudgetExhausted = campaign_mod.BudgetExhausted
CampaignError = campaign_mod.CampaignError
CampaignLocked = campaign_mod.CampaignLocked

from src.models.llm import LLMError, MockLLMProvider  # noqa: E402


def new_campaign(tmp_path: Path, *, cap: int = 8, lock: bool = True) -> Campaign:
    """A campaign holding its lock, which is how the entry point runs one: spending
    without the lock is refused, so a helper that did not take it would test nothing."""
    campaign = Campaign.create(
        tmp_path / "campaign-001",
        campaign_id="test-001",
        cap=cap,
        authorization="offline test",
        questions=["Q06", "Q10", "Q14", "Q01"],
    )
    if lock:
        campaign.acquire_lock()
    return campaign


def reopen(tmp_path: Path, *, lock: bool = True) -> Campaign:
    """Reopen the campaign as a restarted process would, taking the lock again."""
    campaign = Campaign.open(tmp_path / "campaign-001")
    if lock:
        campaign.acquire_lock()
    return campaign


def response(model="gemini-3.8-flash", usage=None):
    return SimpleNamespace(
        text="{}",
        model_version=model,
        usage=usage or {"prompt_tokens": 10, "output_tokens": 5},
        finish_reason="STOP",
        latency_s=0.1,
    )


# ----------------------------------------------------------- L1: cumulative budget


def test_a_restarted_process_does_not_get_its_budget_back(tmp_path):
    """The defect: the old counter lived in memory, so every process started at zero."""
    first = new_campaign(tmp_path, cap=8)
    for i in range(3):
        attempt = first.reserve(question_id="Q06", attempt=i + 1)
        first.resolve(attempt, outcome="ok", returned_model="gemini-3.8-flash")
    assert first.spent() == 3

    # A completely fresh object, as a new process would see it.
    reopened = Campaign.open(tmp_path / "campaign-001")
    assert reopened.spent() == 3
    assert reopened.remaining() == 5


def test_the_cumulative_cap_is_enforced_across_restarts(tmp_path):
    campaign = new_campaign(tmp_path, cap=4)
    for i in range(4):
        attempt = campaign.reserve(question_id="Q06", attempt=i + 1)
        campaign.resolve(attempt, outcome="ok", returned_model="gemini-3.8-flash")
    campaign.release_lock()
    reopened = reopen(tmp_path)
    assert reopened.remaining() == 0
    with pytest.raises(BudgetExhausted) as excinfo:
        reopened.reserve(question_id="Q06", attempt=5)
    assert "needs a new campaign" in str(excinfo.value)


def test_a_partially_consumed_campaign_is_never_reset(tmp_path):
    campaign = new_campaign(tmp_path, cap=8)
    campaign.resolve(
        campaign.reserve(question_id="Q06", attempt=1),
        outcome="ok",
        returned_model="gemini-3.8-flash",
    )
    # Creating over the top of it is refused rather than silently starting afresh.
    with pytest.raises(CampaignError) as excinfo:
        Campaign.create(
            tmp_path / "campaign-001",
            campaign_id="test-001",
            cap=8,
            authorization="offline test",
            questions=["Q06"],
        )
    assert "already exists" in str(excinfo.value)
    assert Campaign.open(tmp_path / "campaign-001").spent() == 1


def test_an_unauthorized_new_campaign_is_rejected(tmp_path):
    with pytest.raises(CampaignError) as excinfo:
        Campaign.open(tmp_path / "never-created")
    assert "explicit" in str(excinfo.value)


def test_outputs_are_unique_and_cannot_overwrite(tmp_path):
    campaign = new_campaign(tmp_path)
    first = campaign.output_path("pilot_run.json")
    first.write_text("{}")
    second = campaign.output_path("pilot_run.json")
    assert second != first
    assert first.exists() and not second.exists()
    second.write_text("{}")
    assert campaign.output_path("pilot_run.json") not in (first, second)


def test_the_harness_no_longer_offers_a_rerun_flag():
    source = (ROOT / "scripts" / "phase4_live_pilot.py").read_text(encoding="utf-8")
    assert "--allow-rerun" not in source
    assert "allow_rerun" not in source
    # And the false claims that went with it are gone.
    assert "is NOT reset by a rerun" not in source
    assert "new timestamped run" not in source


# ------------------------------------------------- L2: per-attempt durable accounting


def test_an_interrupted_attempt_stays_charged_and_identifiable(tmp_path):
    """Reserved, then the process dies. The attempt must remain visible and spent."""
    campaign = new_campaign(tmp_path)
    attempt_id = campaign.reserve(question_id="Q06", attempt=1)  # never resolved

    reopened = Campaign.open(tmp_path / "campaign-001")
    unresolved = reopened.unresolved()
    assert [a["attempt_id"] for a in unresolved] == [attempt_id]
    assert reopened.spent() == 1, "an unknown outcome must count against the budget"
    assert reopened.summary()["attempts_by_state"] == {"unresolved": 1}


def test_an_unresolved_attempt_blocks_further_provider_calls(tmp_path):
    campaign = new_campaign(tmp_path)
    campaign.reserve(question_id="Q06", attempt=1)
    provider = LedgeredProvider(
        MockLLMProvider(responses=['{"x": 1}']),
        Campaign.open(tmp_path / "campaign-001"),
        expected_model="mock-model",
    )
    provider.begin_question("Q06")
    with pytest.raises(CampaignError) as excinfo:
        provider.generate_json(system="s", prompt="p", schema={})
    assert "unresolved" in str(excinfo.value)


def test_the_reservation_is_written_before_the_provider_is_called(tmp_path):
    """If the ledger were written after the call, a crash would lose the request."""
    campaign = new_campaign(tmp_path)
    seen: dict[str, int] = {}

    class Watcher:
        name = "mock"
        model_id = "mock-model"

        def generate_json(self, **kwargs):
            # Mid-call: the reservation must already be on disk.
            seen["spent_during_call"] = Campaign.open(tmp_path / "campaign-001").spent()
            return response(model="mock-model")

    provider = LedgeredProvider(Watcher(), campaign, expected_model="mock-model")
    provider.begin_question("Q06")
    provider.generate_json(system="s", prompt="p", schema={})
    assert seen["spent_during_call"] == 1


def test_a_failed_request_is_charged_and_keeps_its_usage(tmp_path):
    campaign = new_campaign(tmp_path)
    provider = LedgeredProvider(
        MockLLMProvider(responses=[LLMError("rate limited")]),
        campaign,
        expected_model="mock-model",
    )
    provider.begin_question("Q06")
    with pytest.raises(LLMError):
        provider.generate_json(system="s", prompt="p", schema={})
    attempts = list(campaign.attempts().values())
    assert len(attempts) == 1
    assert attempts[0]["state"] == "error"
    assert "rate limited" in attempts[0]["failure"]
    assert campaign.spent() == 1


def test_usage_is_totalled_from_the_ledger_including_failures(tmp_path):
    campaign = new_campaign(tmp_path)
    ok = campaign.reserve(question_id="Q06", attempt=1)
    campaign.resolve(ok, outcome="ok", returned_model="m", usage={"prompt_tokens": 100})
    failed = campaign.reserve(question_id="Q10", attempt=1)
    campaign.resolve(failed, outcome="error", usage={"prompt_tokens": 40}, failure="boom")
    assert campaign.token_totals() == {"prompt_tokens": 140}


def test_the_ledger_is_append_only_and_replayable(tmp_path):
    campaign = new_campaign(tmp_path)
    attempt = campaign.reserve(question_id="Q06", attempt=1)
    campaign.resolve(attempt, outcome="ok", returned_model="m")
    lines = campaign.ledger_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    assert [json.loads(line)["event"] for line in lines] == ["reserved", "ok"]
    assert campaign.attempts()[attempt]["state"] == "ok"


# ------------------------------------------------------ concurrency protection


def test_two_processes_cannot_hold_the_same_campaign(tmp_path):
    new_campaign(tmp_path, lock=False)
    first = Campaign.open(tmp_path / "campaign-001")
    second = Campaign.open(tmp_path / "campaign-001")
    first.acquire_lock()
    try:
        with pytest.raises(CampaignLocked) as excinfo:
            second.acquire_lock()
        assert "locked by" in str(excinfo.value)
    finally:
        first.release_lock()
    # Released, so the next process may proceed.
    second.acquire_lock()
    second.release_lock()


def test_the_lock_is_released_on_the_context_manager_exit(tmp_path):
    new_campaign(tmp_path, lock=False)
    with Campaign.open(tmp_path / "campaign-001"):
        assert (tmp_path / "campaign-001" / "campaign.lock").exists()
    assert not (tmp_path / "campaign-001" / "campaign.lock").exists()


# --------------------------------------------- L3: identity checked before a retry


def test_an_unexpected_model_raises_before_a_retry_can_happen(tmp_path):
    """The case the authorization names: wrong model, then invalid JSON.

    The old harness checked identity after ``run_research`` returned, so attempt 2 had
    already been sent. Raising from the wrapper means the retry never happens.
    """
    campaign = new_campaign(tmp_path)
    inner = MockLLMProvider(
        responses=["not json at all", "not json either"], model_id="gemini-3.6-flash"
    )
    provider = LedgeredProvider(inner, campaign, expected_model="gemini-3.8-flash")
    provider.begin_question("Q06")
    with pytest.raises(CampaignError) as excinfo:
        provider.generate_json(system="s", prompt="p", schema={})
    assert "gemini-3.6-flash" in str(excinfo.value)
    # Exactly one request reached the provider: no retry followed the wrong model.
    assert len(inner.calls) == 1
    assert campaign.spent() == 1


def test_a_missing_model_identity_is_rejected(tmp_path):
    campaign = new_campaign(tmp_path)

    class NoIdentity:
        name = "mock"
        model_id = "gemini-3.8-flash"

        def generate_json(self, **kwargs):
            return response(model=None)

    provider = LedgeredProvider(NoIdentity(), campaign, expected_model="gemini-3.8-flash")
    provider.begin_question("Q06")
    with pytest.raises(CampaignError) as excinfo:
        provider.generate_json(system="s", prompt="p", schema={})
    assert "no model identity" in str(excinfo.value)
    # Still charged: the request did go out.
    assert campaign.spent() == 1


def test_the_identity_check_happens_after_the_attempt_is_resolved(tmp_path):
    """A rejected identity must not leave the attempt unresolved: it did complete."""
    campaign = new_campaign(tmp_path)

    class WrongModel:
        name = "mock"
        model_id = "gemini-3.8-flash"

        def generate_json(self, **kwargs):
            return response(model="gemini-3.6-flash")

    provider = LedgeredProvider(WrongModel(), campaign, expected_model="gemini-3.8-flash")
    provider.begin_question("Q06")
    with pytest.raises(CampaignError):
        provider.generate_json(system="s", prompt="p", schema={})
    attempts = list(campaign.attempts().values())
    assert attempts[0]["state"] == "ok"
    assert attempts[0]["returned_model"] == "gemini-3.6-flash"
    assert campaign.unresolved() == []


def test_a_correct_identity_passes_through(tmp_path):
    campaign = new_campaign(tmp_path)

    class RightModel:
        name = "mock"
        model_id = "gemini-3.8-flash"

        def generate_json(self, **kwargs):
            return response(model="gemini-3.8-flash")

    provider = LedgeredProvider(RightModel(), campaign, expected_model="gemini-3.8-flash")
    provider.begin_question("Q06")
    assert provider.generate_json(system="s", prompt="p", schema={}).model_version == (
        "gemini-3.8-flash"
    )
    assert campaign.spent() == 1
    assert campaign.unresolved() == []


# ------------------------------------------------------------------ live-run gating


def test_a_live_run_requires_a_campaign_directory():
    source = (ROOT / "scripts" / "phase4_live_pilot.py").read_text(encoding="utf-8")
    assert "a live run needs --campaign" in source


def test_the_summary_states_the_counting_rule(tmp_path):
    campaign = new_campaign(tmp_path)
    campaign.reserve(question_id="Q06", attempt=1)
    summary = campaign.summary()
    assert summary["spent"] == 1
    assert "unresolved" in summary["counting_rule"]
    assert summary["unresolved_attempt_ids"]
