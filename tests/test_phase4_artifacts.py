"""Phase 4 artifacts: the claims the findings make must hold against the stored files.

These tests guard the things that would quietly rot: the frozen baseline, the
question split being fixed before measurement, the separation of provisional from
reviewed labels, and the restriction that no live Gemini call was made.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PHASE4 = ROOT / "benchmarks" / "phase4"
SYSTEMS = ("europe_pmc_keyword", "bm25", "embeddinggemma_question", "perturbevidence_full")


def read_json(name: str) -> dict:
    return json.loads((PHASE4 / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def questions() -> list[dict]:
    return read_json("questions.json")["questions"]


@pytest.fixture(scope="module")
def rankings() -> dict:
    return read_json("rankings.json")


@pytest.fixture(scope="module")
def metrics() -> dict:
    return read_json("retrieval_metrics.json")


def test_the_baseline_pins_the_released_commit_and_prompt():
    baseline = read_json("baseline.json")
    assert baseline["released"]["commit"] == "fdddd70617f4e68d48b3cb037efe771ceaca0c11"
    assert baseline["prompt"]["version"] == "research-report-v2"
    assert baseline["prompt"]["template_sha256"].startswith("7eb77e883156601d")
    assert baseline["prompt"]["decoded_values_in_prompt"] is False


def test_the_question_set_is_the_size_the_authorization_asks_for(questions):
    assert 12 <= len(questions) <= 16
    ids = [q["id"] for q in questions]
    assert len(set(ids)) == len(ids)


def test_every_question_is_assigned_to_a_split_and_both_splits_are_used(questions):
    splits = {q["split"] for q in questions}
    assert splits == {"development", "reserved"}
    assert sum(q["split"] == "reserved" for q in questions) >= 4


def test_the_required_themes_are_all_covered(questions):
    required = {
        "erythroid_differentiation",
        "ribosome_biogenesis",
        "myc_mechanism",
        "positive_residual_genes",
        "negative_residual_genes",
        "direct_experimental",
        "cross_cell_line",
        "contradictory_or_insufficient",
    }
    assert required <= {q["theme"] for q in questions}


def test_some_questions_require_abstention(questions):
    assert sum(bool(q["expects_abstention"]) for q in questions) >= 3


def test_the_corpus_manifest_stores_identifiers_and_not_abstract_text():
    manifest = read_json("corpus_manifest.json")
    assert manifest["papers"]
    for paper in manifest["papers"]:
        assert set(paper) >= {"key", "abstract_sha256", "found_by"}
        assert "abstract" not in paper
        assert len(paper["abstract_sha256"]) == 64
    assert "redistribution" in manifest


def test_the_corpus_was_built_from_three_query_families():
    manifest = read_json("corpus_manifest.json")
    assert set(manifest["queries"]) == {"perturbevidence", "keyword", "broad"}
    assert len(manifest["queries"]["perturbevidence"]) == 4
    assert not manifest["errors"], manifest["errors"]


def test_every_system_ranked_the_same_frozen_pool(rankings, questions):
    assert rankings["pool_size"] == len(read_json("corpus_manifest.json")["papers"])
    assert set(rankings["rankings"]) == {q["id"] for q in questions}
    for block in rankings["rankings"].values():
        for system in SYSTEMS:
            assert block[system], system
            assert len(block[system]) <= rankings["depth"]


def test_the_pool_for_annotation_is_the_union_of_the_top_results(rankings):
    for block in rankings["rankings"].values():
        union = set()
        for system in SYSTEMS:
            union |= set(block[system])
        assert set(block["pooled_for_annotation"]) == union


def test_every_judged_paper_has_a_provisional_label_and_fact_tags():
    rows = list(
        csv.DictReader(
            (PHASE4 / "relevance_provisional.tsv").open(encoding="utf-8"), delimiter="\t"
        )
    )
    assert len(rows) >= 400
    for row in rows:
        assert row["provisional_label"] in {"direct", "contextual", "irrelevant"}
        assert row["fact_tags"].strip()


def test_the_human_template_has_the_same_rows_with_the_label_left_blank():
    provisional = list(
        csv.DictReader(
            (PHASE4 / "relevance_provisional.tsv").open(encoding="utf-8"), delimiter="\t"
        )
    )
    template = list(
        csv.DictReader((PHASE4 / "relevance_template.tsv").open(encoding="utf-8"), delimiter="\t")
    )
    assert len(provisional) == len(template)
    assert [(r["question_id"], r["paper_key"]) for r in provisional] == [
        (r["question_id"], r["paper_key"]) for r in template
    ]
    assert all(row["human_label"] == "" for row in template)


def test_the_metrics_say_the_labels_are_provisional_and_recall_is_pooled(metrics):
    assert "provisional" in metrics["label_provenance"].lower()
    assert "not" in metrics["pooled_recall_caveat"].lower()
    assert metrics["gain"] == {"direct": 2, "contextual": 1, "irrelevant": 0}


def test_every_system_is_scored_on_both_splits_as_well_as_overall(metrics):
    for system in SYSTEMS:
        assert set(metrics["by_system"][system]) == {"all", "development", "reserved"}
        for split in ("development", "reserved"):
            assert metrics["by_system"][system][split]["questions"] > 0


def test_the_measured_ranking_order_is_what_the_findings_report(metrics):
    """The findings say the full strategy ranks last; if that changes, the prose is stale."""
    by_ndcg = {s: metrics["by_system"][s]["all"]["mean_ndcg_at_12"] for s in SYSTEMS}
    assert min(by_ndcg, key=by_ndcg.get) == "perturbevidence_full"
    assert by_ndcg["embeddinggemma_question"] > by_ndcg["perturbevidence_full"]
    for metric in ("mean_precision_at_5", "mean_precision_at_12", "mean_ndcg_at_5"):
        reserved = {s: metrics["by_system"][s]["reserved"][metric] for s in SYSTEMS}
        assert min(reserved, key=reserved.get) == "perturbevidence_full", metric
    for metric in ("mean_precision_at_12", "mean_ndcg_at_12", "mean_pooled_recall_at_12"):
        reserved = {s: metrics["by_system"][s]["reserved"][metric] for s in SYSTEMS}
        assert reserved["perturbevidence_full"] < reserved["bm25"], metric
        assert reserved["perturbevidence_full"] < reserved["embeddinggemma_question"], metric


def test_the_report_audit_records_that_no_v2_report_exists():
    audit = read_json("report_audit.json")
    versions = {info.get("prompt_version") for info in audit["reports_in_the_repository"].values()}
    assert versions == {"research-report-v1"}
    assert audit["finding_no_v2_report"]["statement"]
    assert audit["quotation_verification"]["verified_verbatim"] == 5


def test_the_audit_leaves_classification_metrics_uncomputed_and_says_why():
    audit = read_json("report_audit.json")
    assert "Not computed" in audit["metrics_not_computed"]["accuracy_macro_f1_confusion_matrix"]
    assert "single annotator" in audit["metrics_not_computed"]["annotator_agreement"]


def test_every_audited_claim_carries_the_rubrics_fields():
    audit = read_json("report_audit.json")
    for claim in audit["claims"]:
        assert set(claim) >= {
            "claim_id",
            "statement",
            "cited",
            "generated_label",
            "provisional_review_label",
            "context_compatible",
            "overstated",
            "residual_confused_with_control",
            "unsupported_magnitude",
        }


def test_track_a_omits_the_incomparable_metrics_and_says_why():
    track_a = read_json("track_a_biological_consistency.json")
    text = json.dumps(track_a).lower()
    assert "pearson" in text and "z-unit" in text or "z unit" in text
    assert "training-family" in text or "training family" in text


def test_track_a_scores_tokens_against_the_residual_not_the_control():
    track_a = read_json("track_a_biological_consistency.json")
    text = json.dumps(track_a)
    assert "residual" in text
    assert "change_vs_control" in text


def test_the_live_evaluation_is_only_proposed():
    text = (PHASE4 / "proposed_live_evaluation.md").read_text(encoding="utf-8")
    assert "Nothing in this file has been run" in text
    assert "No billing is enabled" in text
    assert not (PHASE4 / "live").exists(), "a live run directory exists; Phase 4 made no call"


def test_the_rubric_separates_relevance_from_support_and_marks_labels_provisional():
    text = (PHASE4 / "annotation_rubric.md").read_text(encoding="utf-8")
    assert "never be reported as independent validation" in text
    assert "Distinguish relevance from support" in text or "Keep the two apart" in text
    assert "direct` = 2" in text or "`direct` = 2" in text


def test_the_findings_keep_the_negative_results():
    text = (ROOT / "docs" / "phase4" / "findings.md").read_text(encoding="utf-8")
    assert "last on every metric overall" in text
    assert "does not demonstrate generalization" in text
    assert "not biologically validated" in text
    assert "$0" in text


def test_no_restricted_data_was_committed():
    assert not (PHASE4 / "abstracts.jsonl").exists()
    for path in PHASE4.iterdir():
        assert path.suffix != ".h5ad"
