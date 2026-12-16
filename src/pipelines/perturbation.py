"""Load a precomputed CellGemma prediction with its experimental context and provenance.

Reads run folders laid out like ``benchmarks/gpu_reference/greedy`` and never writes to
them. ``model_predictions`` in a report comes from here, straight from the files.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np

from src.pipelines.schemas import (
    ExperimentContext,
    GeneLFC,
    ModelPredictions,
    PredictedGene,
    PredictionProvenance,
)
from src.utils.compare import parse_signed_genes

REPO_ROOT = Path(__file__).resolve().parents[2]
GPU_REFERENCE = REPO_ROOT / "benchmarks" / "gpu_reference"
DEMO_RUN_DIR = GPU_REFERENCE / "greedy"

#: The CellGemma model and revision the committed runs and their decoder belong to (the
#: notebook's attribution table). The k562 decoder files at this revision reproduce the
#: committed ``predicted_expr.npy`` within tolerance (np.allclose); their sha256 are
#: pinned so a change upstream is detected rather than silently used
#: (scripts/investigate_decoder.py).
CELLGEMMA_MODEL_ID = "google/cellgemma-e4b"
CELLGEMMA_REVISION = "6212145e0131d3744171739ea5232afc6aaa7c76"
K562_DECODER_SHA256 = {
    "config.json": "d424d3f4e6637258a8dc82788c0d508d5cda845ce1c8eb2e77f368205a9714ce",
    "mean_delta_global.json": "4ad1790a79ce45ee77a1b6b6d022492433d4837a11a8b2e758e969acbfb3d69c",
    "model.safetensors": "1e1b1eb065444018a47fad38250bac63d53dce702c07e5893fd8bd10d2791b67",
}
#: Sidecar provenance for the committed runs; the run files themselves are never edited.
PROVENANCE_MANIFEST = GPU_REFERENCE / "provenance.json"

# The initial demonstration: notebooks/01_cellgemma_inference.ipynb, section 5.
# The intervention is a CRISPRi knockdown, not a knockout: the prompt field is
# "Gene knockdown:", the Hugging Face card says the k562 decoder is "for K562 CRISPRi",
# and the model card lists the K562 data as Nadig & Replogle CRISPR interference screens.
MYC_K562_CONTEXT = ExperimentContext(
    cell_line="K562",
    dataset="CellGemma k562 controls (controls_sample.json) with the k562 ExpressionDecoder",
    perturbation_type="CRISPRi knockdown",
    perturbation_target="MYC",
    perturbation_prompt=(
        'Gene knockdown: MYC knowledge-graph sentence (knockdown_perturbation_text("MYC"))'
    ),
    cell_index=0,
    modality_sources=[
        "https://huggingface.co/google/cellgemma-e4b",
        "https://gemma.ai/models/cellgemma/model-card/",
    ],
    notes=(
        "Knockdown (partial loss of expression), not knockout. One control cell; CellGemma "
        "predicts the residual shift beyond the dataset-wide mean perturbation response."
    ),
)

RUN_FILES = ("generated_text.txt", "predicted_lfc.npy", "run_info.json")
#: Files ``load_prediction`` reads: each must have a checksum in the provenance manifest,
#: and match it, before ``context_for_run`` accepts a run.
REQUIRED_RUN_CHECKSUMS = (
    "generated_text.txt",
    "predicted_expr.npy",
    "predicted_lfc.npy",
    "run_info.json",
)
SHARED_PREDICTION_FILES = ("genes.npy", "k562_baseline.npy")

# The decoded values come from the official notebook's ExpressionDecoder, reproduced
# on CPU within numerical tolerance. They are experimental: see docs/decoder-direction-caveat.md.
DECODER_CAVEAT = (
    "Decoded expression values are experimental and are not used in the report. "
    "CellGemma's output here is a 25-gene list (the generation budget was 50 tokens), far "
    "shorter than the average list lengths in the k562 decoder's stored training-feature "
    "statistics (about 1,000 up and 600 down genes). On this short list every decoded "
    "residual has the opposite sign to its token; when both list-length inputs are raised "
    "together to synthetic lengths of 200 genes or more, the same 25 genes decode with "
    "their tokens' signs, though agreement deteriorates toward the bottom of such long "
    "synthetic lists. A separate, experimental full-length prediction for the same cell "
    "(512 entries, ending at EOS) supports the short list as the explanation: decoded "
    "inside it, the top 25 entries agree with their tokens, but agreement falls to zero in "
    "the bottom quarter of each list. The decoder is not validated, and matching signs "
    "would not make the decoded magnitudes reliable. Decoded LFC values (change vs the "
    "untreated control) also include the dataset-wide mean shift. Reports use the signed "
    "tokens and their order only; decoded values were not given to the LLM."
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO_ROOT), *args],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


#: The committed reference runs' last commit and file checksums, for hosts without git
#: (``scripts/write_reference_manifest.py``; a test keeps it equal to what git says).
REFERENCE_MANIFEST = Path(__file__).with_name("reference_manifest.json")


def reference_manifest_entry(run_dir: Path) -> dict | None:
    try:
        rel = run_dir.resolve().relative_to(REPO_ROOT).as_posix()
        return json.loads(REFERENCE_MANIFEST.read_text(encoding="utf-8")).get(rel)
    except (ValueError, OSError, json.JSONDecodeError):
        return None


def _source_commit(run_dir: Path) -> tuple[str | None, bool | None]:
    """Last commit that touched ``run_dir``, and whether the files differ from it.

    From git when it is available with full history. Without git (some hosts have no
    ``git`` binary, or no ``.git``) or in a shallow clone, from the committed reference
    manifest: its commit, and "modified" decided by
    comparing the files' sha256 with the manifest's, so the answer stays verifiable.
    """
    try:
        rel = run_dir.resolve().relative_to(REPO_ROOT)
    except ValueError:
        return None, None
    # A shallow clone (CI, possibly the host) knows only its tip, so ``git log`` would
    # name the wrong commit: use the manifest there, as when git is missing.
    shallow = _git("rev-parse", "--is-shallow-repository") == "true"
    commit = None if shallow else _git("log", "-1", "--format=%H", "--", str(rel)) or None
    if commit:
        status = _git("status", "--porcelain", "--", str(rel))
        return commit, (bool(status) if status is not None else None)
    entry = reference_manifest_entry(run_dir)
    if not entry:
        return None, None
    expected = entry.get("file_sha256", {})
    modified = any(
        not (run_dir / name).exists() or _sha256(run_dir / name) != digest
        for name, digest in expected.items()
    )
    return entry.get("commit"), modified


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(path)


class PredictionContextError(ValueError):
    """A prediction folder whose experimental context cannot be established."""


def context_for_run(run_dir: str | Path) -> ExperimentContext:
    """The experimental context of a committed run, or ``PredictionContextError``.

    Fail closed: a folder is accepted only if the provenance manifest lists it, allows
    reports from it, states the same cell line, cell, perturbation and target as the
    context returned, records a sha256 for every file the report reads, and those run
    files and the shared ``genes.npy`` and ``k562_baseline.npy`` still match it. Anything else
    (another folder, an edited file, a drug run) would otherwise be labelled MYC/K562.
    """
    try:
        rel = Path(run_dir).resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        rel = None
    try:
        manifest = json.loads(PROVENANCE_MANIFEST.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        msg = f"cannot read {_display_path(PROVENANCE_MANIFEST)}: {e}"
        raise PredictionContextError(msg) from e
    entry = manifest.get("runs", {}).get(rel) if rel else None
    if entry is None:
        raise PredictionContextError(
            f"{run_dir} is not a run listed in {_display_path(PROVENANCE_MANIFEST)}, so its "
            "cell line, cell and perturbation are unknown; refusing to label it "
            f"{MYC_K562_CONTEXT.perturbation_target}/{MYC_K562_CONTEXT.cell_line}"
        )
    if not entry.get("cli_reports_allowed"):
        raise PredictionContextError(f"{rel} is listed but not allowed for reports")
    stated = entry.get("context", {})
    expected = {
        "cell_line": MYC_K562_CONTEXT.cell_line,
        "cell_index": MYC_K562_CONTEXT.cell_index,
        "perturbation_type": MYC_K562_CONTEXT.perturbation_type,
        "perturbation_target": MYC_K562_CONTEXT.perturbation_target,
    }
    wrong = {k: stated.get(k) for k, v in expected.items() if stated.get(k) != v}
    if wrong:
        raise PredictionContextError(f"{rel} has a different context: {wrong}")
    run = REPO_ROOT / rel
    recorded = entry.get("files_sha256") or {}
    missing = [name for name in REQUIRED_RUN_CHECKSUMS if name not in recorded]
    if missing:
        raise PredictionContextError(
            f"{rel}: the manifest records no checksum for {', '.join(missing)}"
        )
    shared = manifest.get("shared_files") or {}
    checks = {run / name: digest for name, digest in recorded.items()}
    for name in SHARED_PREDICTION_FILES:
        digest = (shared.get(name) or {}).get("sha256")
        if not digest:
            raise PredictionContextError(f"the manifest records no checksum for {name}")
        checks[run.parent / name] = digest
    changed = [
        path.relative_to(REPO_ROOT).as_posix()
        for path, digest in checks.items()
        if not path.is_file() or _sha256(path) != digest
    ]
    if changed:
        raise PredictionContextError(
            f"{rel}: files missing or changed since the manifest was written: {', '.join(changed)}"
        )
    return MYC_K562_CONTEXT


def load_prediction(
    run_dir: str | Path = DEMO_RUN_DIR,
    context: ExperimentContext = MYC_K562_CONTEXT,
    genes_path: str | Path | None = None,
    top_lfc: int = 10,
) -> tuple[ModelPredictions, PredictionProvenance]:
    """Read a run folder; ``genes.npy`` (decoder gene order) defaults to the parent folder."""
    run_dir = Path(run_dir)
    genes_path = Path(genes_path) if genes_path else run_dir.parent / "genes.npy"
    text = (run_dir / "generated_text.txt").read_text(encoding="utf-8")
    info = json.loads((run_dir / "run_info.json").read_text(encoding="utf-8"))
    lfc = np.load(run_dir / "predicted_lfc.npy")
    baseline_path = run_dir.parent / "k562_baseline.npy"
    expr_path = run_dir / "predicted_expr.npy"
    residual = None
    if baseline_path.exists() and expr_path.exists():
        residual = np.load(expr_path) - np.load(baseline_path)
    gene_names = [str(g).upper() for g in np.load(genes_path, allow_pickle=True)]
    if len(gene_names) != lfc.shape[0]:
        raise ValueError(f"{genes_path} has {len(gene_names)} genes, LFC has {lfc.shape[0]}")
    index = {g: i for i, g in enumerate(gene_names)}

    up: list[PredictedGene] = []
    down: list[PredictedGene] = []
    seen: set[str] = set()
    for rank, token in enumerate(parse_signed_genes(text), start=1):
        symbol = token[1:].upper()
        if symbol in seen:  # keep the first (highest-ranked) call for a gene
            continue
        seen.add(symbol)
        i = index.get(symbol)
        gene = PredictedGene(
            symbol=symbol,
            direction="up" if token[0] == "+" else "down",
            rank=rank,
            lfc=float(lfc[i]) if i is not None else None,
            residual=float(residual[i]) if i is not None and residual is not None else None,
        )
        (up if gene.direction == "up" else down).append(gene)

    order = np.argsort(-np.abs(lfc), kind="stable")[:top_lfc]
    predictions = ModelPredictions(
        source=f"CellGemma ({info.get('model_id', 'unknown model')}), precomputed run",
        generated_text=text.strip(),
        up=up,
        down=down,
        top_abs_lfc=[GeneLFC(symbol=gene_names[i], lfc=float(lfc[i])) for i in order],
    )

    commit, modified = _source_commit(run_dir)
    sampled = bool(info.get("do_sample"))
    decoding = f"sampled (temperature={info.get('temperature')})" if sampled else "greedy"
    framework = ", ".join(
        f"{k} {info[k]}" for k in ("torch", "transformers") if info.get(k) is not None
    )
    provenance = PredictionProvenance(
        source="precomputed",
        run_dir=_display_path(run_dir),
        model_id=info.get("model_id", "unknown"),
        accelerator=info.get("device", "unknown"),
        framework=framework,
        decoding=decoding,
        max_new_tokens=info.get("max_new_tokens"),
        source_commit=commit,
        modified_since_commit=modified,
        file_sha256={name: _sha256(run_dir / name) for name in RUN_FILES},
    )
    return predictions, provenance
