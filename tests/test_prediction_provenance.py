"""v0.1.3: pinned revisions, the sidecar provenance manifest, the decoder investigation
results and the fail-closed prediction context of the CLI."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from src.pipelines import perturbation
from src.pipelines.perturbation import (
    CELLGEMMA_REVISION,
    GPU_REFERENCE,
    K562_DECODER_SHA256,
    MYC_K562_CONTEXT,
    PROVENANCE_MANIFEST,
    PredictionContextError,
    context_for_run,
)

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "benchmarks" / "decoder_investigation" / "k562_myc_cell0.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MANIFEST = json.loads(PROVENANCE_MANIFEST.read_text(encoding="utf-8"))


def test_the_manifest_accounts_for_every_reference_file_with_its_checksum():
    listed = {}
    for rel, entry in MANIFEST["runs"].items():
        for name, digest in entry["files_sha256"].items():
            listed[f"{rel}/{name}"] = digest
    for name, entry in MANIFEST["shared_files"].items():
        listed[f"benchmarks/gpu_reference/{name}"] = entry["sha256"]
    for rel, entry in MANIFEST["unusable_outputs"].items():
        listed[rel] = entry["sha256"]
    on_disk = {
        p.relative_to(ROOT).as_posix()
        for p in GPU_REFERENCE.rglob("*")
        if p.is_file() and p != PROVENANCE_MANIFEST
    }
    assert set(listed) == on_disk
    for rel, digest in listed.items():
        assert _sha(ROOT / rel) == digest, rel


def test_the_manifest_pins_the_revisions_and_keeps_run_info_verbatim():
    source = MANIFEST["source"]
    assert source["documented"]["model_revision"] == CELLGEMMA_REVISION
    assert source["k562_decoder"]["files_sha256"] == K562_DECODER_SHA256
    assert source["notebook_sha256"] == _sha(ROOT / source["notebook"])
    for rel, entry in MANIFEST["runs"].items():
        info = json.loads((ROOT / rel / "run_info.json").read_text(encoding="utf-8"))
        assert entry["generation"]["recorded_in_run_info"] == info
        assert "finish reason (end of turn vs token budget)" in entry["generation"]["not_recorded"]
        assert "not recorded" in entry["generation"]["inferred"]["termination"]
    # The notebook states the same revision as the code pins.
    notebook = (ROOT / source["notebook"]).read_text(encoding="utf-8")
    assert CELLGEMMA_REVISION in notebook


def test_scripts_download_the_decoder_only_at_the_pinned_revision():
    for name in ("check_decoder_signs", "investigate_decoder"):
        text = (ROOT / "scripts" / f"{name}.py").read_text(encoding="utf-8")
        calls = text.count("hf_hub_download(")
        assert calls >= 1, name
        assert calls == text.count("revision=CELLGEMMA_REVISION"), name


def test_the_greedy_reference_run_is_accepted_and_the_sampled_run_is_comparison_only():
    assert context_for_run(GPU_REFERENCE / "greedy") == MYC_K562_CONTEXT
    assert context_for_run("benchmarks/gpu_reference/greedy") == MYC_K562_CONTEXT
    assert MANIFEST["runs"]["benchmarks/gpu_reference/sampled"]["context"]["cell_index"] == 0
    with pytest.raises(PredictionContextError, match="not allowed"):
        context_for_run(GPU_REFERENCE / "sampled")


@pytest.mark.parametrize(
    "folder",
    [GPU_REFERENCE, GPU_REFERENCE / "nonexistent", ROOT],
)
def test_unlisted_folders_are_refused(folder):
    with pytest.raises(PredictionContextError, match="not a run listed"):
        context_for_run(folder)


def test_a_copy_outside_the_repository_is_refused(tmp_path):
    copy = tmp_path / "greedy"
    shutil.copytree(GPU_REFERENCE / "greedy", copy)
    with pytest.raises(PredictionContextError, match="refusing to label it MYC/K562"):
        context_for_run(copy)


def _fake_repo(tmp_path, monkeypatch, edit):
    """A copy of the reference runs and manifest under a stand-in repository root."""
    root = tmp_path / "repo"
    shutil.copytree(GPU_REFERENCE, root / "benchmarks" / "gpu_reference")
    manifest_path = root / "benchmarks" / "gpu_reference" / "provenance.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    edit(root, manifest)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(perturbation, "REPO_ROOT", root)
    monkeypatch.setattr(perturbation, "PROVENANCE_MANIFEST", manifest_path)
    return root / "benchmarks" / "gpu_reference" / "greedy"


def test_an_edited_prediction_file_is_refused(tmp_path, monkeypatch):
    def edit(root, manifest):
        path = root / "benchmarks" / "gpu_reference" / "greedy" / "generated_text.txt"
        path.write_text("+MYC -GYPB", encoding="utf-8")

    with pytest.raises(PredictionContextError, match="generated_text.txt"):
        context_for_run(_fake_repo(tmp_path, monkeypatch, edit))


@pytest.mark.parametrize("name", ["genes.npy", "k562_baseline.npy"])
def test_an_altered_shared_file_is_refused(tmp_path, monkeypatch, name):
    def edit(root, manifest):
        path = root / "benchmarks" / "gpu_reference" / name
        np.save(path, np.load(path, allow_pickle=True)[::-1])

    with pytest.raises(PredictionContextError, match=f"benchmarks/gpu_reference/{name}"):
        context_for_run(_fake_repo(tmp_path, monkeypatch, edit))


@pytest.mark.parametrize("name", ["genes.npy", "k562_baseline.npy"])
def test_a_missing_shared_file_is_refused(tmp_path, monkeypatch, name):
    def edit(root, manifest):
        (root / "benchmarks" / "gpu_reference" / name).unlink()

    with pytest.raises(PredictionContextError, match="missing or changed"):
        context_for_run(_fake_repo(tmp_path, monkeypatch, edit))


@pytest.mark.parametrize("name", ["genes.npy", "k562_baseline.npy"])
def test_a_shared_file_without_a_recorded_checksum_is_refused(tmp_path, monkeypatch, name):
    def edit(root, manifest):
        del manifest["shared_files"][name]

    with pytest.raises(PredictionContextError, match=f"no checksum for {name}"):
        context_for_run(_fake_repo(tmp_path, monkeypatch, edit))


@pytest.mark.parametrize("name", perturbation.REQUIRED_RUN_CHECKSUMS)
def test_a_run_file_without_a_recorded_checksum_is_refused(tmp_path, monkeypatch, name):
    def edit(root, manifest):
        del manifest["runs"]["benchmarks/gpu_reference/greedy"]["files_sha256"][name]

    with pytest.raises(PredictionContextError, match=f"no checksum for {name}"):
        context_for_run(_fake_repo(tmp_path, monkeypatch, edit))


def test_a_run_with_another_context_or_not_allowed_is_refused(tmp_path, monkeypatch):
    def other_target(root, manifest):
        manifest["runs"]["benchmarks/gpu_reference/greedy"]["context"]["perturbation_target"] = (
            "TP53"
        )

    with pytest.raises(PredictionContextError, match="different context"):
        context_for_run(_fake_repo(tmp_path / "a", monkeypatch, other_target))

    def not_allowed(root, manifest):
        manifest["runs"]["benchmarks/gpu_reference/greedy"]["cli_reports_allowed"] = False

    with pytest.raises(PredictionContextError, match="not allowed"):
        context_for_run(_fake_repo(tmp_path / "b", monkeypatch, not_allowed))


def test_the_cli_stops_before_any_work_for_an_unknown_folder(tmp_path, capsys):
    shutil.copytree(GPU_REFERENCE / "greedy", tmp_path / "run")
    cli = _script("research_report")
    code = cli.main(
        ["q", "--provider", "mock", "--run-dir", str(tmp_path / "run"), "--out", str(tmp_path)]
    )
    assert code == 2
    assert "refusing to label it MYC/K562" in capsys.readouterr().err
    assert not list(tmp_path.glob("*.json"))


def test_the_cli_stops_before_any_work_when_a_shared_file_changed(tmp_path, monkeypatch, capsys):
    def edit(root, manifest):
        path = root / "benchmarks" / "gpu_reference" / "k562_baseline.npy"
        np.save(path, np.load(path) + 1.0)

    run = _fake_repo(tmp_path, monkeypatch, edit)
    cli = _script("research_report")

    def no_work(*args, **kwargs):
        raise AssertionError("retrieval or a model call was attempted")

    # Phase 6B: the CLI resolves the prediction through select_prediction, which runs
    # context_for_run first, so the refusal still happens before any provider, embedder or
    # pipeline call. Those three are the work this test forbids.
    for name in ("get_provider", "get_embedder", "run_research"):
        monkeypatch.setattr(cli, name, no_work)
    out = tmp_path / "out"
    code = cli.main(["q", "--provider", "mock", "--run-dir", str(run), "--out", str(out)])
    assert code == 2
    assert "k562_baseline.npy" in capsys.readouterr().err
    assert not out.exists() or not list(out.glob("*"))


# -- decoder investigation results ----------------------------------------------------------


RESULT = json.loads(RESULTS.read_text(encoding="utf-8"))


def test_the_investigation_results_belong_to_the_pinned_decoder_and_committed_runs():
    assert RESULT["revision"] == CELLGEMMA_REVISION
    assert RESULT["decoder_files_sha256"] == K562_DECODER_SHA256
    for run in ("greedy", "sampled"):
        r = RESULT["runs"][run]
        tokens = (GPU_REFERENCE / run / "generated_text.txt").read_text(encoding="utf-8").split()
        assert r["tokens"] == len(tokens) == 25 and r["strictly_alternating_signs"]
        assert r["matches_committed_predicted_expr_within_tolerance"] is True
        assert r["zero_or_nonfinite_residuals"] == 0
        assert r["sign_agreement_notebook_encoding"] == 0
        # The committed arrays give the same notebook-encoding residuals.
        index = {
            str(g).upper(): i
            for i, g in enumerate(np.load(GPU_REFERENCE / "genes.npy", allow_pickle=True))
        }
        residual = np.load(GPU_REFERENCE / run / "predicted_expr.npy") - np.load(
            GPU_REFERENCE / "k562_baseline.npy"
        )
        for token, value in r["residuals_notebook_encoding"].items():
            assert abs(residual[index[token[1:]]] - value) < 1e-3, token


def test_the_decoder_free_mean_shift_check_is_reproduced_from_the_committed_arrays():
    inv = _script("investigate_decoder")  # importing it needs no torch
    for run in ("greedy", "sampled"):
        assert inv.mean_shift_implication(run) == RESULT["runs"][run]["mean_shift_check"]
    assert RESULT["runs"]["greedy"]["mean_shift_check"]["undetermined_vs_control"] == [
        "-VIM",
        "+UROD",
    ]


def test_the_recorded_findings_match_the_documentation():
    stats = RESULT["training_feature_statistics"]
    assert stats["n_up"]["mean"] > 900 and stats["n_down"]["mean"] > 500
    for run in ("greedy", "sampled"):
        series = RESULT["counterfactual_list_lengths"]["runs"][run]
        by_total = {x["n_up"] + x["n_down"]: x["sign_agreement"] for x in series}
        assert by_total[25] == 0
        assert all(by_total[t] == 25 for t in by_total if t >= 200)
    caveat = (ROOT / "docs" / "decoder-direction-caveat.md").read_text(encoding="utf-8")
    for phrase in (
        "0 of 25",
        "25/25",
        "stored training-feature statistics",
        "together",
        "does not\n   separate the effect of total length",
        "expected to begin with the same 25 tokens",
        "deteriorates toward the bottom",
        "unconfirmed",  # kept in the dated history
        "supports truncation as the explanation",
        "**not** validated",
        "507",
    ):
        assert phrase in caveat, phrase
    # Means and SDs do not give a training range or frequency; nothing may claim either.
    current = [
        "README.md",
        "docs/limitations.md",
        "docs/decoder-direction-caveat.md",
        "docs/tutorial.md",
        "docs/articles/01-beyond-cellgemma.md",
        "docs/release/v0.1.3-release-notes.md",
        "docs/release/v0.1.4-release-notes.md",
        "docs/phase3/findings.md",
        "app/content.py",
        "site/index.html",
        "src/pipelines/perturbation.py",
    ]
    for rel in current:
        text = (ROOT / rel).read_text(encoding="utf-8")
        for claim in ("typical training range", "were rare", "mostly trained on", "exactly, "):
            assert claim not in text, (rel, claim)


def test_the_investigation_records_its_verified_inputs():
    inputs = RESULT["prediction_inputs"]
    assert inputs["manifest"] == "benchmarks/gpu_reference/provenance.json"
    assert len(inputs["files_sha256"]) == 2 + 2 * 3
    for rel, digest in inputs["files_sha256"].items():
        assert _sha(ROOT / rel) == digest, rel
    assert RESULT["reproduction_tolerance"] == {
        "function": "numpy.allclose",
        "rtol": 1e-5,
        "atol": 1e-4,
    }
    inv = _script("investigate_decoder")
    assert inv.verified_inputs() == inputs


def test_zero_and_nonfinite_residuals_never_count_as_agreement():
    inv = _script("investigate_decoder")
    order = ["+A", "-B", "-C", "-D", "+E", "-F"]
    values = np.array([0.0, 0.0, np.nan, -np.inf, np.inf, -0.5])
    assert inv.agreement(order, values) == 1  # only -F
    assert inv.zero_or_nonfinite(values) == 5
    assert inv.signed_share(np.array([0.0, -1.0, np.nan, -2.0]), want_positive=False) == 0.5
    assert inv.signed_share(np.array([0.0, 1.0, np.inf, 2.0]), want_positive=True) == 0.5


def test_the_investigation_uses_the_cache_only_unless_downloads_are_allowed(monkeypatch):
    huggingface_hub = pytest.importorskip("huggingface_hub")
    inv = _script("investigate_decoder")
    calls = []

    def fake_download(repo, filename, revision, local_files_only):
        calls.append((revision, local_files_only))
        raise huggingface_hub.errors.LocalEntryNotFoundError("not cached")

    monkeypatch.setattr(huggingface_hub, "hf_hub_download", fake_download)
    with pytest.raises(SystemExit, match="--allow-download"):
        inv.load_decoder()
    with pytest.raises(SystemExit, match="download failed"):
        inv.load_decoder(allow_download=True)
    assert calls == [(CELLGEMMA_REVISION, True), (CELLGEMMA_REVISION, False)]
