"""Phase 5C: the interpretation benchmark, the v2 freeze, and the experimental variant.

The benchmark's value is that it is a *recorded measurement* of what the production checker
catches. These tests fail if the measurement drifts without the record being updated, in
either direction: a newly detected failure mode is as much a change as a newly missed one.
"""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from phase5c_benchmark import pipeline_sufficiency, run  # noqa: E402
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
    assert "a number may appear in your report only if it appears in an abstract" in text  # F09a
    assert "may never take a predicted gene as their subject" in text  # F03a
    assert "attribute it to the paper it comes from" in text  # F02a
    assert "do not call a knockdown a knockout" in text  # F02b
    assert "never cut a span so that a negation" in text  # F07f
    assert "calls its own finding correlative" in text  # F06
    assert "do not declare insufficiency and then assert a conclusion" in text  # F08c


# --------------------------------------------------------------------- the benchmark


def test_the_recorded_baseline_matches_a_fresh_run():
    recorded = json.loads((PHASE5C / "benchmark_baseline.json").read_text(encoding="utf-8"))
    fresh = run(experimental=False)
    assert fresh["totals"] == recorded["totals"]
    assert [r["fixture"] for r in fresh["results"]] == [r["fixture"] for r in recorded["results"]]
    for new, old in zip(fresh["results"], recorded["results"], strict=True):
        assert new["outcome"] == old["outcome"], new["fixture"]
        assert new["issue_kinds"] == old["issue_kinds"], new["fixture"]


def test_every_deterministic_fixture_is_detected_and_no_control_is_flagged():
    result = run(experimental=False)
    assert result["totals"]["actually_detected"] == result["totals"]["expected_detected"]
    assert result["totals"]["false_positives"] == 0


def test_every_fixture_declares_its_taxonomy_modes_or_is_a_control():
    taxonomy = (ROOT / "docs" / "phase5c" / "taxonomy.md").read_text(encoding="utf-8")
    for fx in fixtures():
        if not fx.modes:
            assert "control" in fx.tags, fx.name
            continue
        for mode in fx.modes:
            assert f"{mode} —" in taxonomy or f"| {mode} " in taxonomy, f"{fx.name}: {mode}"


def test_the_sufficiency_rules_match_the_pipeline():
    """The benchmark reimplements run_research's post-validation sufficiency rules. If the
    pipeline's rules change, this test fails rather than the benchmark drifting silently."""
    source = inspect.getsource(rp.run_research)
    for line in (
        'sufficiency = "insufficient" if not cleaned.published_evidence else "limited"',
        'not cleaned.published_evidence and sufficiency == "sufficient"',
    ):
        assert line in source, line
    mirrored = inspect.getsource(pipeline_sufficiency)
    assert '"insufficient" if not cleaned.published_evidence else "limited"' in mirrored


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


def test_a_number_present_in_a_source_is_not_flagged_but_an_absent_one_is():
    present = next(f for f in fixtures() if f.name == "f09_legitimate_number_from_the_source")
    absent = next(f for f in fixtures() if f.name == "f09a_invented_fold_change_and_p_value")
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
        if row["expectation"] == "miss" and not row["experimental_flags"]
        for mode in row["modes"]
    }
    assert untriaged == {"F01c", "F05b", "F06", "F07f"}
