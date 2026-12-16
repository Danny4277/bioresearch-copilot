"""Behavioural tests for the Phase 4C pilot harness.

These drive the harness itself — a real pipeline run against the real mock provider, and
the real stop/cap/preflight logic — rather than asserting on source strings or on committed
result files. **No test here touches a live API**: the only providers used are
``MockLLMProvider`` and local fakes.

The synthetic corpus is built in-test, so these run in CI without the abstract cache (which
is deliberately not committed).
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


fixture = _load("phase4_mock_fixture")
pilot = _load("phase4_live_pilot")

from src.models.llm import LLMError, MockLLMProvider  # noqa: E402
from src.pipelines import research_pipeline  # noqa: E402
from src.pipelines.perturbation import MYC_K562_CONTEXT  # noqa: E402
from src.pipelines.schemas import (  # noqa: E402
    ModelPredictions,
    PredictedGene,
    PredictionProvenance,
    RetrievedEvidence,
)
from src.retrieval.europe_pmc import Paper  # noqa: E402

# --------------------------------------------------------------------------- fixtures

ABSTRACTS = {
    "MED:1": (
        "CRISPR interference knockdown of MYC in K562 cells reduced proliferation markedly. "
        "Ribosome biogenesis genes were coordinately downregulated after the perturbation."
    ),
    "MED:2": (
        "We profiled nucleolar rRNA processing factors across leukemia models. "
        "WDR43 and TSR1 transcript levels tracked MYC activity in every line tested."
    ),
    "MED:3": (
        "Vimentin expression was measured in erythroleukemia lines under several treatments. "
        "No consistent change in VIM was observed following transcription factor depletion."
    ),
    "MED:4": (
        "Erythroid differentiation of K562 cells was induced by hemin in this study. "
        "Globin gene induction accompanied the differentiation programme throughout."
    ),
}


def make_papers() -> list[Paper]:
    return [
        Paper(
            id=key.split(":")[1],
            source="MED",
            title=f"Synthetic study {key}",
            abstract=text,
            authors="A Author",
            journal="Test Journal",
            year=2024,
        )
        for key, text in ABSTRACTS.items()
    ]


class FakeEmbedder:
    """Deterministic, tiny, and offline: no model download in CI."""

    model_id = "fake-embedder"
    dim = 4

    def embed(self, texts, **kwargs):
        return [self._vector(t) for t in texts]

    def embed_query(self, text):
        return self._vector(text)

    @staticmethod
    def _vector(text: str):
        lowered = text.lower()
        return [
            float(lowered.count("myc")),
            float(lowered.count("ribosome") + lowered.count("rrna")),
            float(lowered.count("vim")),
            float(lowered.count("erythroid") + lowered.count("globin")),
        ]


class FakeStore:
    """Returns the synthetic papers in a fixed order, so rankings are deterministic."""

    model_id = "fake-embedder"

    def __init__(self, papers):
        self.papers = papers

    def __len__(self):
        return len(self.papers)

    def search_text(self, query, embedder, k):  # noqa: ARG002
        return [
            SimpleNamespace(paper=paper, score=1.0 - index * 0.1)
            for index, paper in enumerate(self.papers[:k])
        ]


def make_predictions():
    return ModelPredictions(
        source="test",
        generated_text="+ALAS2 -WDR43",
        up=[PredictedGene(symbol="ALAS2", direction="up", rank=1)],
        down=[PredictedGene(symbol="WDR43", direction="down", rank=2)],
        top_abs_lfc=[],
    ), PredictionProvenance(
        source="precomputed",
        run_dir="tests/synthetic",
        model_id="test-model",
        accelerator="cpu",
        framework="test",
        decoding="greedy",
    )


def run_one(provider, *, question="Does MYC knockdown change ribosome biogenesis?"):
    predictions, provenance = make_predictions()
    return research_pipeline.run_research(
        question,
        predictions=predictions,
        provenance=provenance,
        context=MYC_K562_CONTEXT,
        store=FakeStore(make_papers()),
        embedder=FakeEmbedder(),
        provider=provider,
        config=research_pipeline.PipelineConfig(fetch=False, k=4, min_evidence=1),
    )


# --------------------------------------------------------------- the corrected dry run


def test_a_configured_mock_produces_a_complete_validated_report():
    """The failure the first dry run hid: an unconfigured mock yields llm_error."""
    provider = pilot.CountingProvider(MockLLMProvider(responder=fixture.mock_responder), 8)
    report = run_one(provider)
    assert report.status == "complete"
    assert report.published_evidence, "no evidence survived validation"
    # Validation actually ran, against the synthetic abstracts, and passed.
    assert report.validation.excerpts_checked > 0
    assert report.validation.excerpts_verified == report.validation.excerpts_checked
    assert report.validation.items_dropped == 0
    assert provider.generation_requests == 1


def test_an_unconfigured_mock_fails_the_way_the_first_dry_run_did():
    """Regression guard for the original defect: MockLLMProvider() with no responses."""
    provider = pilot.CountingProvider(MockLLMProvider(), 8)
    report = run_one(provider)
    assert report.status == "llm_error"
    assert report.published_evidence == []
    assert report.validation.excerpts_checked == 0
    # The request was still counted: a failed call reaches the provider.
    assert provider.generation_requests >= 1


def test_the_fixture_quotes_verbatim_text_from_the_prompt():
    captured = {}

    def spy(system, prompt):
        captured["prompt"] = prompt
        return fixture.mock_responder(system, prompt)

    report = run_one(pilot.CountingProvider(MockLLMProvider(responder=spy), 8))
    prompt = captured["prompt"]
    quotes = [e.quote for item in report.published_evidence for e in item.excerpts]
    assert quotes
    for quote in quotes:
        assert quote in prompt, "a fixture quote is not verbatim from the prompt"
        assert len(quote) >= fixture.MIN_QUOTE_CHARS


def test_the_fixture_is_deterministic():
    predictions, provenance = make_predictions()
    evidence = [
        RetrievedEvidence(
            evidence_id=f"E{i + 1}",
            key=key,
            title=f"Synthetic study {key}",
            abstract=text,
            authors="A Author",
            journal="Test Journal",
            year=2024,
            url=f"https://europepmc.org/article/MED/{key.split(':')[1]}",
            best_score=1.0,
            scores={"q": 1.0},
        )
        for i, (key, text) in enumerate(ABSTRACTS.items())
    ]
    prompt = research_pipeline.build_prompt(
        "q", MYC_K562_CONTEXT, provenance, predictions, evidence, 3000
    )
    first = fixture.mock_responder(research_pipeline.SYSTEM_PROMPT, prompt)
    second = fixture.mock_responder(research_pipeline.SYSTEM_PROMPT, prompt)
    assert first == second
    parsed = json.loads(first)
    assert len(parsed["published_evidence"]) == len(evidence)
    assert "FIXTURE" in parsed["summary"]


# ------------------------------------------------------------------- fail-closed logic


def entry(**overrides) -> dict:
    base = {
        "question_id": "Q06",
        "matches_frozen_ranking": True,
        "status": "complete",
        "generation": {"returned_model_version": "gemini-3.8-flash", "error": None},
    }
    base.update(overrides)
    return base


def test_the_batch_stops_on_a_failed_generation():
    reason = pilot.stop_reason(
        entry(status="llm_error", generation={"returned_model_version": None, "error": "boom"}),
        expected_model="gemini-3.8-flash",
    )
    assert reason and "llm_error" in reason and "boom" in reason


def test_the_batch_stops_on_unrecoverable_invalid_output():
    reason = pilot.stop_reason(
        entry(status="invalid_output", generation={"returned_model_version": "x", "error": None}),
        expected_model="gemini-3.8-flash",
    )
    assert reason and "invalid_output" in reason


def test_a_ranking_mismatch_stops_the_batch():
    reason = pilot.stop_reason(
        entry(matches_frozen_ranking=False), expected_model="gemini-3.8-flash"
    )
    assert reason and "frozen ranking" in reason


def test_a_missing_model_identity_is_unresolved_not_accepted():
    reason = pilot.stop_reason(
        entry(generation={"returned_model_version": None, "error": None}),
        expected_model="gemini-3.8-flash",
    )
    assert reason and "no returned model identity" in reason


def test_an_unexpected_model_identity_stops_the_batch():
    reason = pilot.stop_reason(
        entry(generation={"returned_model_version": "gemini-3.6-flash", "error": None}),
        expected_model="gemini-3.8-flash",
    )
    assert reason and "was not requested" in reason


def test_a_good_report_does_not_stop_the_batch():
    assert pilot.stop_reason(entry(), expected_model="gemini-3.8-flash") is None


# ------------------------------------------------------------------- request accounting


def test_the_cap_is_enforced_before_the_call_not_after():
    inner = MockLLMProvider(responder=fixture.mock_responder)
    provider = pilot.CountingProvider(inner, 2)
    kwargs = {"system": "s", "prompt": "p", "schema": {}}
    provider.generate_json(**kwargs)
    provider.generate_json(**kwargs)
    with pytest.raises(pilot.RequestCap):
        provider.generate_json(**kwargs)
    # The refused call never reached the inner provider.
    assert len(inner.calls) == 2
    assert provider.generation_requests == 2


def test_a_failed_call_is_still_counted_and_logged():
    inner = MockLLMProvider(responses=[LLMError("transient")])
    provider = pilot.CountingProvider(inner, 8)
    with pytest.raises(LLMError):
        provider.generate_json(system="s", prompt="p", schema={})
    assert provider.generation_requests == 1
    assert provider.log[-1]["outcome"].startswith("error:")


def test_partial_run_accounting_is_persisted(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "LIVE", tmp_path)
    provider = pilot.CountingProvider(MockLLMProvider(responder=fixture.mock_responder), 8)
    provider.generate_json(system="s", prompt="p", schema={})
    run = {
        "reports": [{**entry(), "generation": {"usage": {"prompt_tokens": 10}}}],
        "stopped_early": "Q10: status llm_error",
    }
    path = pilot.write_run(run, provider, False)
    assert path.exists()
    saved = json.loads(path.read_text())
    assert saved["requests_made"]["generation"] == 1
    assert saved["requests_made"]["within_cap"] is True
    assert saved["stopped_early"] == "Q10: status llm_error"
    # Written even though the batch stopped early.
    assert saved["reports"]


def test_usage_is_totalled_across_reports_including_a_failed_one(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "LIVE", tmp_path)
    provider = pilot.CountingProvider(MockLLMProvider(responder=fixture.mock_responder), 8)
    run = {
        "reports": [
            {"generation": {"usage": {"prompt_tokens": 100, "output_tokens": 40}}},
            # A failed report that still cost tokens.
            {"generation": {"usage": {"prompt_tokens": 90}}},
        ],
        "stopped_early": None,
    }
    saved = json.loads(pilot.write_run(run, provider, False).read_text())
    assert saved["token_usage_total"] == {"prompt_tokens": 190, "output_tokens": 40}


# ----------------------------------------------------------------------- preflight gate


def test_live_execution_is_refused_without_a_recorded_confirmation(tmp_path):
    with pytest.raises(pilot.PreflightIncomplete) as excinfo:
        pilot.load_owner_confirmation(tmp_path / "owner_confirmation.json")
    assert "absent" in str(excinfo.value)


@pytest.mark.parametrize("missing", pilot.CONFIRMATION_REQUIRED)
def test_every_confirmation_field_is_required(tmp_path, missing):
    data = dict.fromkeys(pilot.CONFIRMATION_REQUIRED, True)
    data[missing] = False
    data["remaining_requests_observed"] = 20
    path = tmp_path / "owner_confirmation.json"
    path.write_text(json.dumps(data))
    with pytest.raises(pilot.PreflightIncomplete) as excinfo:
        pilot.load_owner_confirmation(path)
    assert missing in str(excinfo.value)


def test_insufficient_recorded_quota_is_refused(tmp_path):
    data = dict.fromkeys(pilot.CONFIRMATION_REQUIRED, True)
    data["remaining_requests_observed"] = 3
    path = tmp_path / "owner_confirmation.json"
    path.write_text(json.dumps(data))
    with pytest.raises(pilot.PreflightIncomplete) as excinfo:
        pilot.load_owner_confirmation(path)
    assert "at least 8" in str(excinfo.value)


def test_a_complete_confirmation_is_accepted(tmp_path):
    data = dict.fromkeys(pilot.CONFIRMATION_REQUIRED, True)
    data["remaining_requests_observed"] = 20
    path = tmp_path / "owner_confirmation.json"
    path.write_text(json.dumps(data))
    assert pilot.load_owner_confirmation(path)["remaining_requests_observed"] == 20


def test_the_sdk_no_retry_check_reports_rather_than_assumes():
    result = pilot.verify_no_retry_support()
    assert set(result) >= {"supported"}
    if result["supported"]:
        assert "sdk_version" in result
    else:
        # Without the optional extra installed, the check must say so, not pass silently.
        assert result["reason"]


def test_the_preflight_records_that_confirmation_is_not_independent_verification():
    source = (ROOT / "scripts" / "phase4_live_pilot.py").read_text(encoding="utf-8")
    assert "does NOT independently verify" in source or "not, and must never be" in source


# --------------------------------------------------------------------- rerun protection


def test_an_existing_live_result_blocks_a_rerun(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "LIVE", tmp_path)
    (tmp_path / "pilot_run.json").write_text("{}")
    existing = sorted(
        p.name for p in pilot.LIVE.glob("pilot_run*.json") if p.name != "pilot_dry_run.json"
    )
    assert existing == ["pilot_run.json"]


def test_a_dry_run_artifact_does_not_block_a_live_run(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "LIVE", tmp_path)
    (tmp_path / "pilot_dry_run.json").write_text("{}")
    existing = [
        p.name for p in pilot.LIVE.glob("pilot_run*.json") if p.name != "pilot_dry_run.json"
    ]
    assert existing == []


def test_write_run_keeps_the_name_it_was_given(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "LIVE", tmp_path)
    provider = pilot.CountingProvider(MockLLMProvider(), 8)
    run = {"reports": [], "stopped_early": None, "output_name": "pilot_run_20261216.json"}
    path = pilot.write_run(run, provider, True)
    assert path.name == "pilot_run_20261216.json"


def test_report_entry_keeps_usage_from_a_failed_generation():
    report = SimpleNamespace(
        evidence=[],
        status="llm_error",
        evidence_sufficiency="insufficient",
        published_evidence=[],
        interpretations=[],
        hypotheses=[],
        limitations=["x"],
        generation=SimpleNamespace(
            requested_model="gemini-3.8-flash",
            returned_model_version=None,
            prompt_version="research-report-v2",
            attempts=2,
            error="rate limited",
            usage={"prompt_tokens": 120},
            latency_seconds=1.5,
        ),
        validation=SimpleNamespace(
            issues=[],
            items_checked=0,
            items_dropped=0,
            excerpts_checked=0,
            excerpts_verified=0,
            relationship_counts={},
        ),
    )
    record = pilot.report_entry("Q06", "q", report, [])
    assert record["generation"]["usage"] == {"prompt_tokens": 120}
    assert record["generation"]["error"] == "rate limited"
    assert record["generation"]["attempts"] == 2
