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
