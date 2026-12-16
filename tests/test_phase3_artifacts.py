"""Phase 3: parsing rules and the integrity of the recorded experiment artifacts.

These run offline: no model weights, no Hugging Face access, no network.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
PHASE3 = ROOT / "benchmarks" / "phase3"
REFERENCE = ROOT / "benchmarks" / "gpu_reference"


def _module(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses resolve their module through sys.modules
    spec.loader.exec_module(module)
    return module


lib = _module("phase3_lib")
GENES = {g: i for i, g in enumerate(["GYPB", "VIM", "MYC", "ALAS2"])}


def test_parsing_keeps_every_problem_visible():
    parsed = lib.parse_signed_genes("+GYPB -VIM +NOTAGENE junk +GYPB -GYPB + -MYC", GENES)
    assert parsed.up == ["GYPB", "GYPB"] and parsed.down == ["VIM", "GYPB", "MYC"]
    assert parsed.out_of_vocabulary == ["+NOTAGENE"]
    assert parsed.malformed == ["junk"]
    assert parsed.duplicates == ["+GYPB"]
    assert parsed.contradictory == ["-GYPB"]
    assert parsed.empty_symbols == 1
    summary = parsed.summary()
    assert summary["valid_signed_genes"] == 5 and summary["n_up"] == 2


def test_parsing_an_alternating_list_is_reported_as_alternating():
    parsed = lib.parse_signed_genes("+GYPB -VIM +MYC -ALAS2", GENES)
    assert parsed.summary()["strictly_alternating_signs"]
    assert not lib.parse_signed_genes("+GYPB +VIM", GENES).summary()["strictly_alternating_signs"]


def test_zero_and_nonfinite_residuals_never_agree_with_a_token():
    assert lib.same_sign("+GYPB", 0.5) and lib.same_sign("-VIM", -0.5)
    for value in (0.0, -0.0, float("nan"), float("inf"), float("-inf")):
        assert not lib.same_sign("+GYPB", value)
        assert not lib.same_sign("-VIM", value)


def test_prefix_text_drops_a_dangling_sign():
    class FakeTokenizer:
        def decode(self, ids, skip_special_tokens=True):
            return " ".join(["+GYPB", "-VIM", "+"][: len(ids)])

    assert lib.prefix_text([1, 2, 3], 3, FakeTokenizer()) == "+GYPB -VIM"
    assert lib.prefix_text([1, 2], 2, FakeTokenizer()) == "+GYPB -VIM"


def test_notebook_features_match_the_notebook_layout():
    order, rows = lib.notebook_features(["GYPB", "MYC"], ["VIM"])
    assert order == ["+GYPB", "+MYC", "-VIM"]
    assert rows[0] == [1.0, 0.0, 2.0, 1.0] + [0.0] * 7 + [1.0]
    assert rows[2] == [0.0, 0.0, 2.0, 1.0] + [0.0] * 7 + [1.0]


# --- recorded artifacts -------------------------------------------------------------

RUNS = sorted(p for p in PHASE3.glob("*/run.json")) if PHASE3.is_dir() else []


@pytest.mark.skipif(not RUNS, reason="no Phase 3 runs recorded")
@pytest.mark.parametrize("manifest", RUNS, ids=lambda p: p.parent.name)
def test_each_run_manifest_matches_its_files(manifest: Path):
    record = json.loads(manifest.read_text(encoding="utf-8"))
    assert record["revision"] == lib.CELLGEMMA_REVISION
    assert record["context"]["perturbation_target"] == "MYC"
    assert all(record["prompt"]["input_checks_vs_committed_reference"].values())
    for name, digest in record["files_sha256"].items():
        path = manifest.parent / name
        assert path.is_file(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, name
    text = (manifest.parent / "generated_text.txt").read_text(encoding="utf-8")
    assert record["parsed"]["valid_signed_genes"] == len(
        [t for t in text.split() if t.startswith(("+", "-")) and len(t) > 1]
    )
    assert record["generation"]["termination"]["reason"] in {
        "eos",
        "end_of_turn",
        "token_budget",
        "stopped_early_without_eos",
    }


@pytest.mark.skipif(not RUNS, reason="no Phase 3 runs recorded")
def test_a_run_that_stopped_on_the_budget_is_not_called_complete():
    for manifest in RUNS:
        record = json.loads(manifest.read_text(encoding="utf-8"))
        termination = record["generation"]["termination"]
        if termination["reason"] == "token_budget":
            assert termination["hit_budget"] is True
            assert termination["last_token_id"] not in (
                termination["eos_token_id"],
                termination["end_of_turn_token_id"],
            )


def test_phase3_never_touched_the_committed_reference():
    """The v0.1.3 manifest still describes every reference file exactly."""
    manifest = json.loads((REFERENCE / "provenance.json").read_text(encoding="utf-8"))
    for rel, entry in manifest["runs"].items():
        for name, digest in entry["files_sha256"].items():
            path = ROOT / rel / name
            assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, f"{rel}/{name}"
    for name, entry in manifest["shared_files"].items():
        assert hashlib.sha256((REFERENCE / name).read_bytes()).hexdigest() == entry["sha256"]


@pytest.mark.skipif(
    not (PHASE3 / "decoder_factorial.json").is_file(), reason="no factorial results"
)
def test_the_factorial_probe_separates_length_from_composition():
    results = json.loads((PHASE3 / "decoder_factorial.json").read_text(encoding="utf-8"))
    by_length = results["marginals"]["by_total_length"]
    assert by_length["25"]["share_sign_matches"] < 0.6
    assert by_length["400"]["share_sign_matches"] == 1.0
    # every composition fails at 25 and (bar the extreme) succeeds at 200: length dominates
    short = results["marginals"]["by_up_share_at_total_25"]
    long = results["marginals"]["by_up_share_at_total_200"]
    assert max(v["share_sign_matches"] for v in short.values()) <= 0.5
    assert np.mean([v["share_sign_matches"] for v in long.values()]) > 0.9


# --- repeated genes: occurrence-level tracking ----------------------------------------


def _fake_decode(features, baselines):
    """Deterministic stand-in for the decoder: every feature changes the output."""
    f = np.asarray(features, dtype=float)
    return (np.where(f[:, 0] == 1.0, 1.0, -1.0) * (100 - f[:, 1])) / 100 + 0.001 * f[:, 2]


def _notebook_reconstruct(order: list[str], index: dict[str, int], baseline: np.ndarray):
    """The official notebook's reconstruct_expression, copied, with the fake decoder."""
    tokens = " ".join(order).split()
    up = [t[1:].upper() for t in tokens if t.startswith("+")]
    down = [t[1:].upper() for t in tokens if t.startswith("-")]
    features, ctrl_vals, indices = [], [], []
    for is_up, genes in ((1.0, up), (0.0, down)):
        for rank, gene in enumerate(genes):
            row = [is_up, float(rank), float(len(up)), float(len(down))]
            features.append(row + lib.TASK_ONE_HOT)
            ctrl_vals.append(baseline[index[gene]])
            indices.append(index[gene])
    residual_vec = np.zeros_like(baseline)
    residual_vec[indices] = _fake_decode(features, ctrl_vals)
    return features, residual_vec


REPEATS = ["+GYPB", "-VIM", "+ALAS2", "-MYC", "+GYPB", "-VIM"]


def test_repeated_genes_get_their_own_occurrence_rows():
    rows = lib.occurrence_rows(REPEATS)
    assert [r["occurrence"] for r in rows] == [1, 1, 1, 1, 2, 2]
    assert [r["first_occurrence"] for r in rows] == [True] * 4 + [False] * 2
    assert [r["direction_rank"] for r in rows] == [0, 0, 1, 1, 2, 2]
    assert [r["position"] for r in rows] == [1, 2, 3, 4, 5, 6]
    assert {(r["n_up"], r["n_down"]) for r in rows} == {(3, 3)}


def test_occurrence_features_are_the_notebook_features():
    """Every notebook input row appears once, repeats included, with the same features."""
    baseline = np.array([1.0, 2.0, 3.0, 4.0])
    notebook_rows, _ = _notebook_reconstruct(REPEATS, GENES, baseline)
    ours = lib.occurrence_features(lib.occurrence_rows(REPEATS))
    assert sorted(map(tuple, ours)) == sorted(map(tuple, notebook_rows))


def test_notebook_vector_policy_matches_the_notebook_literally():
    baseline = np.array([1.0, 2.0, 3.0, 4.0])
    control = np.array([0.5, 2.5, 3.0, 4.5])
    decoded = lib.decode_occurrences(
        lib.occurrence_rows(REPEATS), _fake_decode, GENES, baseline, control
    )
    _, residual_vec = _notebook_reconstruct(REPEATS, GENES, baseline)
    values = lib.notebook_vector_values(decoded, len(GENES))
    assert values == {g: float(residual_vec[GENES[g]]) for g in values}
    # the two GYPB occurrences decode differently; neither is lost from the occurrence rows
    gypb = [r["residual"] for r in decoded if r["gene"] == "GYPB"]
    assert len(gypb) == 2 and gypb[0] != gypb[1]


def test_compare_signed_lists_keeps_its_measures_apart():
    a = ["+GYPB", "-VIM", "+ALAS2", "-MYC"]
    b = ["+GYPB", "-MYC", "+ALAS2", "-VIM"]
    c = lib.compare_signed_lists(a, b)
    assert c["common_prefix_entries"] == 1 and c["positional_signed_agreement"] == 2
    assert c["gene_set_overlap"] == 4 and not c["identical"]
    assert c["up"]["same_order"] and c["down"]["same_membership"]
    assert not c["down"]["same_order"]


# --- regression: the recorded long-run decoder analysis ------------------------------

ANALYSIS = PHASE3 / "long8192_mps" / "decoder_analysis.json"
OCCURRENCES = PHASE3 / "long8192_mps" / "decoder_occurrences.csv"


def _full_prefix() -> dict:
    analysis = json.loads(ANALYSIS.read_text(encoding="utf-8"))
    return next(p for p in analysis["prefixes"] if p["is_full_sequence"])


def test_cumulative_sign_agreement_is_as_reported():
    full = _full_prefix()["decoded"]
    assert (full["entries"], full["distinct_genes"], full["repeated_occurrences"]) == (512, 507, 5)
    depth = full["cumulative_by_generation_depth"]
    reported = {"25": 25, "50": 50, "128": 123, "256": 242, "512": 273}
    assert {k: v["occurrence"]["agree"] for k, v in depth.items()} == reported
    occ = full["by_duplicate_policy"]["occurrence"]
    assert occ["token_vs_residual"] == {"agree": 273, "of": 512}
    assert occ["token_vs_decoder_free_change"] == {"agree": 481, "of": 512}
    first = full["by_duplicate_policy"]["first_occurrence"]
    assert first["token_vs_residual"] == {"agree": 269, "of": 507}
    analysis = json.loads(ANALYSIS.read_text(encoding="utf-8"))
    assert analysis["vs_committed_reference"]["reference_tokens_in_full_decode"] == {
        "agree": 25,
        "of": 25,
    }


def test_occurrence_file_is_auditable_and_never_collapses_repeats():
    import csv

    with OCCURRENCES.open(encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["budget_tokens"] == "1026"]
    assert len(rows) == 512
    assert len({(r["token"], r["occurrence"]) for r in rows}) == 512
    assert sum(r["agrees_residual"] == "True" for r in rows) == 273
    assert sum(r["agrees_decoder_free"] == "True" for r in rows) == 481
    first25 = sorted(rows, key=lambda r: int(r["position"]))[:25]
    assert all(r["agrees_residual"] == "True" for r in first25)
    gypb = {r["occurrence"]: float(r["residual"]) for r in rows if r["token"] == "+GYPB"}
    assert set(gypb) == {"1", "2"}
    assert round(gypb["1"], 4) == 0.3737 and round(gypb["2"], 4) == 0.136
    tracked = json.loads(ANALYSIS.read_text(encoding="utf-8"))["tracking_by_occurrence"]
    assert tracked["reference_genes_first_occurrence"]["+GYPB#1"]["1026"]["residual"] == 0.3737


def test_reproduction_measures_are_kept_apart():
    c = json.loads((PHASE3 / "reproduction_comparison.json").read_text(encoding="utf-8"))
    same = c["same_configuration"]
    assert same["baseline50_mps_vs_long8192_mps_first_25"]["identical"]
    assert same["baseline50_mps_vs_long8192_mps_first_25"]["token_ids_identical"]
    assert same["long8192_mps_vs_long_repeat_mps"]["token_ids_identical"]
    cross = c["cross_configuration"]["reference_T4_vs_baseline50_mps"]
    assert not cross["identical"]
    assert (cross["common_prefix_entries"], cross["positional_signed_agreement"]) == (5, 12)
    assert cross["gene_set_overlap"] == 22
    assert not cross["up"]["same_membership"] and not cross["down"]["same_membership"]
