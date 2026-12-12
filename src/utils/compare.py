"""Compare two CellGemma runs (e.g. GPU reference vs TPU) with the Step 1.4 metrics.

Metrics: exact token-ID match, signed gene overlap, LFC Pearson correlation and LFC MAE.
Timings are recorded by the run scripts, not here.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np


def parse_signed_genes(text: str) -> list[str]:
    """Return the ``+GENE`` / ``-GENE`` tokens of a CellGemma response, in order."""
    return [tok for tok in text.split() if len(tok) > 1 and tok[0] in "+-"]


def first_divergence(a: Sequence, b: Sequence) -> int | None:
    """Index of the first position where two sequences differ, or None if identical.

    A length difference counts as a divergence at the end of the shorter sequence.
    """
    for i, (x, y) in enumerate(zip(a, b, strict=False)):
        if x != y:
            return i
    return None if len(a) == len(b) else min(len(a), len(b))


def signed_gene_overlap(a: Sequence[str], b: Sequence[str]) -> dict[str, float | int]:
    """Overlap of two signed gene lists: same gene with the same sign counts as shared.

    ``sign_conflicts`` counts genes present in both lists with opposite signs.
    """
    sa, sb = set(a), set(b)
    shared = sa & sb
    genes_a = {g[1:]: g[0] for g in sa}
    genes_b = {g[1:]: g[0] for g in sb}
    conflicts = sum(1 for g, s in genes_a.items() if g in genes_b and genes_b[g] != s)
    union = sa | sb
    return {
        "shared": len(shared),
        "jaccard": len(shared) / len(union) if union else 1.0,
        "sign_conflicts": conflicts,
    }


def lfc_metrics(a: np.ndarray, b: np.ndarray) -> dict[str, float]:
    """Pearson correlation, mean absolute error and max absolute error of two LFC vectors."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    if a.shape != b.shape:
        raise ValueError(f"shape mismatch: {a.shape} vs {b.shape}")
    diff = np.abs(a - b)
    return {
        "pearson": float(np.corrcoef(a, b)[0, 1]),
        "mae": float(diff.mean()),
        "max_abs": float(diff.max()),
    }


def compare_runs(ref_dir: str | Path, other_dir: str | Path) -> dict[str, object]:
    """Compare two run folders laid out like ``benchmarks/gpu_reference/greedy``."""
    ref_dir, other_dir = Path(ref_dir), Path(other_dir)
    ref_genes = parse_signed_genes((ref_dir / "generated_text.txt").read_text(encoding="utf-8"))
    other_genes = parse_signed_genes((other_dir / "generated_text.txt").read_text(encoding="utf-8"))
    result: dict[str, object] = {
        "genes_identical": ref_genes == other_genes,
        "first_gene_divergence": first_divergence(ref_genes, other_genes),
        "gene_overlap": signed_gene_overlap(ref_genes, other_genes),
        "lfc": lfc_metrics(
            np.load(ref_dir / "predicted_lfc.npy"), np.load(other_dir / "predicted_lfc.npy")
        ),
    }
    ref_ids, other_ids = ref_dir / "token_ids.npy", other_dir / "token_ids.npy"
    if ref_ids.exists() and other_ids.exists():
        a, b = np.load(ref_ids).tolist(), np.load(other_ids).tolist()
        result["token_ids_identical"] = a == b
        result["first_token_divergence"] = first_divergence(a, b)
    return result
