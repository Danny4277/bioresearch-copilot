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

# The decoded values come from the official notebook's ExpressionDecoder, reproduced
# exactly on CPU. They are experimental: see docs/decoder-direction-caveat.md.
DECODER_CAVEAT = (
    "Decoded expression values are experimental. Reproducing the official notebook's "
    "k562 decoder, every decoded residual has the opposite sign to its CellGemma token, "
    "which suggests a possible direction-encoding issue that has not been confirmed. "
    "Decoded LFC values (change vs the untreated control) also include the dataset-wide "
    "mean shift, so their sign can legitimately differ from a token. Reports use the "
    "signed tokens and ranks only; decoded values were not given to the LLM."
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
