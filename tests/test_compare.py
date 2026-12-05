from pathlib import Path

import numpy as np
import pytest

from src.utils.compare import (
    compare_runs,
    first_divergence,
    lfc_metrics,
    parse_signed_genes,
    signed_gene_overlap,
)

REF = Path(__file__).resolve().parents[1] / "benchmarks" / "gpu_reference"


def test_parse_signed_genes_keeps_order_and_signs():
    assert parse_signed_genes("+GYPB -VIM +HBZ\n") == ["+GYPB", "-VIM", "+HBZ"]
    assert parse_signed_genes("model: + - +A") == ["+A"]


def test_first_divergence():
    assert first_divergence([1, 2, 3], [1, 2, 3]) is None
    assert first_divergence([1, 2, 3], [1, 9, 3]) == 1
    assert first_divergence([1, 2], [1, 2, 3]) == 2


def test_signed_gene_overlap_counts_sign_conflicts():
    out = signed_gene_overlap(["+A", "-B", "+C"], ["+A", "+B", "-D"])
    assert out["shared"] == 1
    assert out["sign_conflicts"] == 1
    assert out["jaccard"] == pytest.approx(1 / 5)


def test_lfc_metrics():
    a = np.array([0.0, 1.0, 2.0])
    out = lfc_metrics(a, a + 0.5)
    assert out["pearson"] == pytest.approx(1.0)
    assert out["mae"] == pytest.approx(0.5)
    with pytest.raises(ValueError):
        lfc_metrics(a, np.zeros(2))


def test_gpu_reference_self_comparison_is_exact():
    out = compare_runs(REF / "greedy", REF / "greedy")
    assert out["genes_identical"] and out["first_gene_divergence"] is None
    assert out["lfc"]["mae"] == 0.0


def test_gpu_reference_sampled_vs_greedy():
    # Pinned from the committed Colab T4 outputs; fails if the reference files change.
    out = compare_runs(REF / "greedy", REF / "sampled")
    assert out["first_gene_divergence"] == 3
    assert out["gene_overlap"]["shared"] == 11
    assert out["lfc"]["pearson"] == pytest.approx(0.983, abs=1e-3)
