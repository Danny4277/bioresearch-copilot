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
    assert "Billing is not enabled" in text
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


def test_the_sensitivity_file_keeps_the_four_quantities_apart():
    s = read_json("track_a_sensitivity.json")
    four = s["the_four_quantities"]
    assert four["which_the_frozen_paired_baseline_used"] == "cellgemma_baseline_minus_control"
    assert "clipped" in four["cellgemma_baseline_minus_control"]
    assert s["clipping_of_the_cellgemma_vector"]["genes_where_clipping_changes_the_value"] > 0


def test_the_net_gain_decomposition_adds_up():
    s = read_json("track_a_sensitivity.json")["reconciliation_of_the_net_gain"]
    parts = s["decomposition"]
    total = (
        parts["among_the_18_opposite_direction_cases"]["net"]
        + parts["among_the_7_cases_where_the_baseline_has_no_direction"]["net"]
        + parts["among_the_412_cases_where_the_prediction_repeats_the_baseline"]["net"]
    )
    assert total == s["net_gain"]
    assert s["check_passes"] is True


def test_the_sign_permutation_baseline_is_separate_from_the_gene_redraw_baseline():
    s = read_json("track_a_sensitivity.json")["baseline_sign_permutation_same_genes"]
    assert s["what_varies"].startswith("direction assignment only")
    assert "re-draws genes" in s["contrast_with_the_frozen_baseline"]


def test_the_residual_sign_balance_is_measured_not_assumed():
    s = read_json("track_a_sensitivity.json")["residual_sign_balance"]
    assert s["positive"] + s["negative"] + s["zero"] == 437
    assert s["majority_class_share"] > 0.5  # so a constant baseline is not at chance
    assert "does not imply balanced signs" in s["note"]


def test_the_leave_myc_out_check_ran():
    s = read_json("track_a_sensitivity.json")["leave_myc_out_mean_shift"]
    assert s["computed"] is True
    assert s["prediction_correct_original"] == s["prediction_correct_leave_myc_out"]


def test_the_metrics_record_what_was_actually_judged():
    m = read_json("retrieval_metrics.json")
    assert "JUDGED SET" in m["pooled_recall_caveat"]
    assert "NOT treated as irrelevant" in m["pooled_recall_caveat"]
    assert "europe_pmc_keyword covers only" in m["candidate_set_asymmetry"]
    assert "no longer an untouched test set" in m["split_status"]
    judged = m["judged_per_question"]
    assert len(judged) == 14
    assert max(judged.values()) < 424  # not the whole pool, and never claimed to be


def test_the_2027_records_were_resolved():
    probe = read_json("coverage_probe.json")["publication_year_2027_records"]
    assert probe["count"] == 6
    assert "legitimate future issue dates" in probe["determination"]
    assert len(probe["records"]) == 6
    for record in probe["records"]:
        assert record["first_published_online"].startswith("2026")


def test_the_probes_do_not_overclaim():
    probe = read_json("coverage_probe.json")
    assert "do NOT establish" in probe["what_the_probes_do_not_show"]


def test_the_annotation_sheets_leak_no_ranking_or_provisional_label():
    index = read_json("annotation/index.json")
    assert index["contains_no_provisional_labels"] is True
    assert index["contains_no_ranking_positions"] is True
    for name in ("relevance_full.tsv", "relevance_pilot.tsv", "claims_pilot.tsv"):
        text = (PHASE4 / "annotation" / name).read_text(encoding="utf-8").lower()
        for leak in ("perturbevidence_full", "embeddinggemma", "bm25", "europe_pmc_keyword"):
            assert leak not in text, f"{name} leaks {leak}"


def test_the_annotation_rows_carry_enough_context_to_judge():
    rows = list(
        csv.DictReader(
            (PHASE4 / "annotation" / "relevance_pilot.tsv").open(encoding="utf-8"), delimiter="\t"
        )
    )
    assert rows
    label_column = next(c for c in rows[0] if c.startswith("label"))
    for value in ("direct", "contextual", "irrelevant"):
        assert value in label_column
    assert any(c.startswith("uncertain") for c in rows[0])
    assert any(c.startswith("insufficient_information") for c in rows[0])
    for row in rows:
        assert row["question"].strip()
        assert row["title"].strip()
        assert row["europe_pmc_link"].startswith("https://europepmc.org/")
        assert row[label_column] == ""


def test_the_pilot_covers_q01_and_strategy_disagreements():
    rows = list(
        csv.DictReader(
            (PHASE4 / "annotation" / "relevance_pilot.tsv").open(encoding="utf-8"), delimiter="\t"
        )
    )
    judged_q01 = read_json("retrieval_metrics.json")["judged_per_question"]["Q01"]
    assert sum(1 for r in rows if r["question_id"] == "Q01") == judged_q01
    reasons = read_json("annotation/index.json")["pilot_row_reasons"]
    assert any("disagree" in " ".join(v) for v in reasons.values())
    claims = list(
        csv.DictReader(
            (PHASE4 / "annotation" / "claims_pilot.tsv").open(encoding="utf-8"), delimiter="\t"
        )
    )
    assert len(claims) == 9
    assert all(row["claim_statement"].strip() for row in claims)


def test_the_annotation_ids_match_the_provisional_set():
    provisional = {
        (r["question_id"], r["paper_key"])
        for r in csv.DictReader(
            (PHASE4 / "relevance_provisional.tsv").open(encoding="utf-8"), delimiter="\t"
        )
    }
    sheet = {
        (r["question_id"], r["paper_key"])
        for r in csv.DictReader(
            (PHASE4 / "annotation" / "relevance_full.tsv").open(encoding="utf-8"), delimiter="\t"
        )
    }
    assert sheet == provisional


def test_the_live_proposal_is_staged_and_counts_requests_not_reports():
    text = (PHASE4 / "proposed_live_evaluation.md").read_text(encoding="utf-8")
    assert "Stage 1" in text and "Stage 2" in text
    assert "Maximum API requests" in text
    assert "Hard stop if zero-cost execution cannot be established" in text
    assert "Billing is not enabled" in text
    assert "removing magnitudes does not make magnitude claims impossible" in text
    assert "thinking" in text.lower()
