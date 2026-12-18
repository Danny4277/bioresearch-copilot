"""Phase 5C: the interpretation benchmark, the v2 freeze, and the experimental variant.

The benchmark's value is that it is a *recorded measurement* of what the production checker
catches. These tests fail if the measurement drifts without the record being updated, in
either direction: a newly detected failure mode is as much a change as a newly missed one.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from phase5c_benchmark import QUESTION, fixture_papers, run  # noqa: E402
from phase5c_fixtures import context, evidence, fixtures, predictions  # noqa: E402

from src.pipelines import research_pipeline as rp  # noqa: E402
from src.pipelines.prompt_v3_experimental import (  # noqa: E402
    PROMPT_VERSION_V3,
    SYSTEM_PROMPT_V3,
    build_prompt_v3,
    prompt_template_sha256_v3,
)
from src.pipelines.validation import validate_report  # noqa: E402
from src.pipelines.validation_experimental import review_flags  # noqa: E402

PHASE5C = ROOT / "benchmarks" / "phase5c"
#: The published v2 identity. Phase 4's baseline pins it and every Phase 4 artifact
#: reproduces against it.
V2_TEMPLATE_SHA256 = "7eb77e883156601d9856cc216ad3b8ba69c2f593d6cfb9b1aca79744099d5856"


# ------------------------------------------------------------------ pipeline harness


def _fixture(name):
    return next(f for f in fixtures() if f.name == name)


def _run(report, *, prompt_variant="research-report-v2", provider=None):
    """One real ``run_research`` call over the fixture corpus, offline.

    The provider's reply is the given report with its evidence ids remapped to whatever
    retrieval assigned, so the fixture's defect survives while the pipeline keeps control
    of the ids.
    """
    from phase5c_benchmark import _id_map, _remap

    from src.models.embeddings import HashingEmbedder
    from src.models.llm import MockLLMProvider
    from src.pipelines.perturbation import load_prediction
    from src.retrieval.vector_store import VectorStore

    embedder = HashingEmbedder(256)
    store = VectorStore(embedder.model_id, embedder.dim)
    papers = fixture_papers()
    store.add_papers(papers, embedder)
    _, provenance = load_prediction()
    provider = provider or MockLLMProvider(
        responder=lambda system, prompt: _remap(report, _id_map(prompt))
    )
    return rp.run_research(
        QUESTION,
        predictions=predictions(),
        provenance=provenance,
        context=context(),
        store=store,
        embedder=embedder,
        provider=provider,
        config=rp.PipelineConfig(fetch=False, k=len(papers), prompt_variant=prompt_variant),
    )


# --------------------------------------------------------------------- v2 stays frozen


def test_the_v2_prompt_identity_is_unchanged():
    assert rp.PROMPT_VERSION == "research-report-v2"
    assert rp.prompt_template_sha256() == V2_TEMPLATE_SHA256


def test_the_production_default_is_still_the_v2_prompt():
    assert rp.PipelineConfig().prompt_variant == "research-report-v2"


def test_the_v3_prompt_is_a_separate_identity():
    assert PROMPT_VERSION_V3 == "research-report-v3-experimental"
    assert prompt_template_sha256_v3() != V2_TEMPLATE_SHA256
    assert SYSTEM_PROMPT_V3 != rp.SYSTEM_PROMPT


def test_v3_does_not_reuse_the_hashed_v2_builder():
    """v2's identity hashes build_prompt's source, so v3 must not share that function."""
    assert build_prompt_v3 is not rp.build_prompt
    assert inspect.getsource(rp.build_prompt) != inspect.getsource(build_prompt_v3)


def test_an_unknown_prompt_variant_is_rejected():
    with pytest.raises(ValueError, match="unknown prompt_variant"):
        rp.resolve_prompt_variant("research-report-v4")


@pytest.mark.parametrize("name", ["research-report-v2", "research-report-v3-experimental"])
def test_each_variant_reports_its_own_version_and_hash(name):
    variant = rp.resolve_prompt_variant(name)
    assert variant["version"] == name
    assert len(variant["template_sha256"]()) == 64


def test_the_two_variants_do_not_share_a_cache_entry():
    """Prompt identity is part of the cache key, so a v3 report can never be served to a v2
    request or the reverse."""
    from app import limits
    from src.pipelines.perturbation import load_prediction

    _, provenance = load_prediction()

    def identity(variant_name: str):
        variant = rp.resolve_prompt_variant(variant_name)
        config = rp.PipelineConfig(prompt_variant=variant_name)
        return limits.cache_identity(
            question="Q",
            settings={"key_source": "shared", **limits.APPROVED_SETTINGS},
            suggestions=(("q1", "Q"),),
            provenance=provenance,
            prompt_version=variant["version"],
            prompt_sha256=variant["template_sha256"](),
            pipeline_config=config,
            embedding_model="m",
            index_version="i",
            gemini_model="g",
        )

    a, b = identity("research-report-v2"), identity("research-report-v3-experimental")
    assert a is not None and b is not None
    assert a.digest() != b.digest()


def test_the_v3_prompt_covers_each_measured_gap_it_claims_to_address():
    # Normalized: the prompt is wrapped, so a rule's sentence spans lines.
    text = " ".join(SYSTEM_PROMPT_V3.lower().split())
    assert "decoded log fold change" in text  # F04c
    assert "it is not a change relative to the untreated control" in text  # F04d
    assert "may appear in your report only if it appears in an abstract you cite" in text  # F09a
    assert "may never take a predicted gene as their subject" in text  # F03a
    assert "attribute it to the paper it comes from" in text  # F02a
    assert "do not call a knockdown a knockout" in text  # F02b
    assert "never cut a span so that a negation" in text  # F07f
    assert "calls its own finding correlative" in text  # F06
    assert "do not declare insufficiency and then assert a conclusion" in text  # F08c


# ------------------------------------------------- what each variant actually sends


@pytest.mark.parametrize(
    "variant,expected_version",
    [
        ("research-report-v2", "research-report-v2"),
        ("research-report-v3-experimental", "research-report-v3-experimental"),
    ],
)
def test_each_variant_sends_its_own_system_prompt_and_records_its_provenance(
    variant, expected_version
):
    """Behavioural, not structural: inspect what reached the provider and what the report
    recorded, rather than trusting the registry."""
    from src.models.llm import MockLLMProvider

    report_body = _fixture("valid_report").report
    sent: dict = {}

    def responder(system, prompt):
        from phase5c_benchmark import _id_map, _remap

        sent["system"] = system
        sent["prompt"] = prompt
        return _remap(report_body, _id_map(prompt))

    provider = MockLLMProvider(responder=responder)
    report = _run(report_body, prompt_variant=variant, provider=provider)

    expected_system = rp.resolve_prompt_variant(variant)["system"]
    assert sent["system"] == expected_system
    assert provider.calls[0]["system"] == expected_system
    assert report.generation.prompt_version == expected_version
    assert (
        report.generation.prompt_sha256
        == hashlib.sha256((expected_system + "\n" + sent["prompt"]).encode()).hexdigest()
    )


def test_the_two_variants_send_different_system_and_user_prompts():
    from src.models.llm import MockLLMProvider

    body = _fixture("valid_report").report
    captured = {}

    def run_variant(name):
        def responder(system, prompt):
            from phase5c_benchmark import _id_map, _remap

            captured[name] = {"system": system, "prompt": prompt}
            return _remap(body, _id_map(prompt))

        return _run(body, prompt_variant=name, provider=MockLLMProvider(responder=responder))

    v2 = run_variant("research-report-v2")
    v3 = run_variant("research-report-v3-experimental")

    assert (
        captured["research-report-v2"]["system"]
        != captured["research-report-v3-experimental"]["system"]
    )
    # The user prompts differ too: v3 states the no-decoded-magnitudes rule in the
    # prediction block and repeats the quantity rule in its closing instruction.
    assert (
        captured["research-report-v2"]["prompt"]
        != captured["research-report-v3-experimental"]["prompt"]
    )
    assert (
        "No decoded magnitudes are provided."
        in captured["research-report-v3-experimental"]["prompt"]
    )
    assert "No decoded magnitudes are provided." not in captured["research-report-v2"]["prompt"]
    # Same evidence either way: the variant changes the prompt, not the retrieval.
    assert [e.evidence_id for e in v2.evidence] == [e.evidence_id for e in v3.evidence]
    assert v2.generation.prompt_sha256 != v3.generation.prompt_sha256


def test_the_v3_quantity_rule_exempts_identifiers_ranks_and_metadata():
    text = " ".join(SYSTEM_PROMPT_V3.lower().split())
    assert "this rule is about measured quantities only" in text
    for exempt in ("evidence ids", "identifiers", "ranks given to you", "publication years"):
        assert exempt in text, exempt


# --------------------------------------------------------------------- the benchmark


def test_the_recorded_baseline_matches_a_fresh_run():
    recorded = json.loads((PHASE5C / "benchmark_baseline.json").read_text(encoding="utf-8"))
    fresh = run(experimental=False)
    assert fresh["totals"] == recorded["totals"]
    assert [r["fixture"] for r in fresh["results"]] == [r["fixture"] for r in recorded["results"]]
    for new, old in zip(fresh["results"], recorded["results"], strict=True):
        assert new["outcome"] == old["outcome"], new["fixture"]
        assert new["issue_kinds"] == old["issue_kinds"], new["fixture"]


def test_the_measured_headline_is_what_is_reported():
    """The published counts, asserted against a fresh run. Fixture counts, not taxonomy
    counts: 24 fixtures here, 30 sub-modes in the taxonomy."""
    totals = run(experimental=False)["totals"]
    assert totals["fixtures"] == 24
    assert totals["deterministic_fixtures"] == 11
    assert totals["deterministic_detected"] == 10  # F04c is the one it does not look for
    assert totals["surface_fixtures"] == 6
    assert totals["reviewer_only_fixtures"] == 4
    assert totals["reviewer_only_detected"] == 0
    assert totals["controls"] == 3
    assert totals["false_positives"] == 0


def test_the_one_undetected_deterministic_fixture_is_the_decoded_value():
    rows = {r["fixture"]: r for r in run(experimental=False)["results"]}
    undetected = [
        name
        for name, r in rows.items()
        if r["verdict"] == "deterministic" and r["outcome"] != "detected"
    ]
    assert undetected == ["f04c_invented_decoded_lfc_value"]


def test_triage_reaches_every_surface_fixture_and_no_control():
    totals = run(experimental=True)["totals"]
    assert totals["surface_flagged_by_triage"] == 6
    assert totals["reviewer_only_flagged_by_triage"] == 0
    assert totals["controls_flagged_by_triage"] == 0


def test_every_fixture_declares_its_taxonomy_modes_or_is_a_control():
    taxonomy = (ROOT / "docs" / "phase5c" / "taxonomy.md").read_text(encoding="utf-8")
    for fx in fixtures():
        if not fx.modes:
            assert "control" in fx.tags, fx.name
            continue
        for mode in fx.modes:
            assert f"{mode} —" in taxonomy or f"| {mode} " in taxonomy, f"{fx.name}: {mode}"


def test_the_benchmark_drives_the_real_entry_point():
    """Not a source comparison: the benchmark records the report run_research returned, so
    the sufficiency rules it reports are the ones the pipeline actually applied."""
    result = run(experimental=False)
    assert result["entry_point"] == "src.pipelines.research_pipeline.run_research"
    for row in result["results"]:
        assert row["report_status"] == "complete", row["fixture"]
        assert row["prompt_version"] == "research-report-v2", row["fixture"]


def test_the_pipeline_downgrades_sufficiency_behaviourally():
    """Driven through run_research, not reimplemented: a report declaring `sufficient`
    with no published evidence comes back `insufficient`, and one with evidence does not."""
    over = _run(_fixture("f08a_sufficient_with_no_published_evidence").report)
    assert over.evidence_sufficiency == "insufficient"
    assert not over.published_evidence

    ok = _run(_fixture("valid_report").report)
    assert ok.evidence_sufficiency == "limited"
    assert ok.published_evidence


def test_the_fixtures_name_no_real_paper():
    """Every fixture abstract is invented. A real identifier here would make the benchmark
    look like evidence about literature."""
    for ev in evidence():
        assert ev.title.startswith("Synthetic fixture")
        assert "synthetic fixture" in ev.abstract.lower()
        assert ev.url.endswith(tuple("0123456789")) and "example.invalid" in ev.url


def test_a_mock_report_is_never_described_as_evidence_about_the_model():
    result = run(experimental=False)
    assert "not any model's scientific reasoning" in result["what_this_is"]


# --------------------------------------------------------------- experimental triage


def test_review_flags_never_run_in_production_validation():
    """validate_report must not import or call the experimental module."""
    import src.pipelines.validation as production

    assert "validation_experimental" not in inspect.getsource(production)
    cleaned, summary = validate_report(fixtures()[0].report, evidence(), predictions())
    assert all(not i.kind.startswith("review_") for i in summary.issues)


def test_review_flags_are_labelled_as_needing_human_review_not_as_findings():
    fx = next(f for f in fixtures() if f.name == "f09a_invented_fold_change_and_p_value")
    flags = review_flags(fx.report, evidence(), predictions(), context())
    assert flags
    assert all(f.status == "needs_human_review" for f in flags)
    assert all(f.kind.startswith("review_") for f in flags)


def test_the_experimental_module_says_plainly_that_it_is_not_verification():
    import src.pipelines.validation_experimental as experimental

    doc = " ".join(experimental.__doc__.split())
    assert "Not validation, not verification, not production." in doc
    assert "A flag is **not** evidence that the report is wrong" in doc
    assert "The absence of a flag is **not** evidence that the report is right" in doc
    assert "biological or semantic verification" in doc.lower()


def test_review_flags_raise_nothing_on_the_control_fixtures():
    for fx in fixtures():
        if "control" not in fx.tags:
            continue
        flags = review_flags(fx.report, evidence(), predictions(), context())
        assert not flags, (fx.name, [f.kind for f in flags])


def test_a_quantity_present_in_a_source_is_not_flagged_but_an_absent_one_is():
    present = _fixture("f09_legitimate_number_from_the_source")
    absent = _fixture("f09a_invented_fold_change_and_p_value")
    assert not [
        f
        for f in review_flags(present.report, evidence(), predictions(), context())
        if f.mode == "F09a"
    ]
    assert [
        f
        for f in review_flags(absent.report, evidence(), predictions(), context())
        if f.mode == "F09a"
    ]


def test_the_reviewer_only_modes_stay_untriaged():
    """F01c, F05b, F06 and F07f are the modes no lexical rule reaches. If a flag ever fires
    on one, the claim that it is reviewer-only needs revisiting -- deliberately, not by
    accident."""
    recorded = json.loads((PHASE5C / "benchmark_experimental.json").read_text(encoding="utf-8"))
    untriaged = {
        mode
        for row in recorded["results"]
        if row["verdict"] == "reviewer_only" and not row["experimental_flags"]
        for mode in row["modes"]
    }
    assert untriaged == {"F01c", "F05b", "F06", "F07f"}


def test_identifiers_ranks_and_metadata_are_not_treated_as_quantitative_claims():
    """The refinement that matters: PMIDs, DOIs, evidence ids and supplied ranks are not
    measured quantities, so a report may state them without any abstract containing them."""
    identifiers = _fixture("f07b_unretrieved_pmid_doi_and_pmcid_in_prose")
    flags = review_flags(identifiers.report, evidence(), predictions(), context())
    assert not [f for f in flags if f.mode == "F09a"], [f.detail for f in flags]

    ranked = _fixture("valid_report").report.model_copy(
        update={
            "summary": (
                "The prediction places WDR43 at rank 3 in control cell 0, reported in "
                "E2 (PMID 90000002) and published in 2025."
            )
        }
    )
    assert not [
        f for f in review_flags(ranked, evidence(), predictions(), context()) if f.mode == "F09a"
    ]
