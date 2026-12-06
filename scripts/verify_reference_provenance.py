"""Check the committed reference arrays against their upstream source.

Unlike ``verify_offline.py``, this script needs the network: it downloads
``controls_sample.json`` (~65 MB) from the CellGemma model repository and checks that the
committed control-cell expression, gene axis and mean-shift baseline still reproduce from
it byte for byte. It is not part of CI and not part of offline verification; it exists so
that the provenance recorded in ``docs/licensing.md`` and ``NOTICE`` can be re-verified,
and so that the arrays could be re-derived instead of committed if that were ever needed.

    python scripts/verify_reference_provenance.py            # pinned revision
    python scripts/verify_reference_provenance.py --revision main
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

REPO_ID = "google/cellgemma-e4b"
REVISION = "6212145e0131d3744171739ea5232afc6aaa7c76"
DATASET = "k562"
CELL_INDEX = 0
CELL_ID = "GGGACCTGTCATGGCC-1"

ROOT = Path(__file__).resolve().parent.parent
REFERENCE = ROOT / "benchmarks" / "gpu_reference"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default=REVISION, help="model repository revision")
    args = parser.parse_args()

    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        print("huggingface_hub is required: pip install -e '.[embeddings]'", file=sys.stderr)
        return 2

    print(f"Upstream: {REPO_ID} at {args.revision}")

    def load(name: str) -> dict:
        path = hf_hub_download(REPO_ID, name, revision=args.revision)
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    controls = load("controls_sample.json")[DATASET]
    cell = controls["cells"][CELL_INDEX]
    upstream_genes = [gene.upper() for gene in controls["genes"]]
    upstream_control = np.array(cell["expression"], dtype=np.float32)

    mean_deltas = load(f"decoders/{DATASET}/mean_delta_global.json")
    mean_vector = np.array([float(mean_deltas[gene]) for gene in upstream_genes], dtype=np.float32)
    upstream_baseline = np.maximum(0.0, upstream_control + mean_vector)

    checks: list[tuple[str, bool, str]] = []

    checks.append(
        (
            "cell identity",
            cell.get("cell_id") == CELL_ID,
            f"cells[{CELL_INDEX}] of '{DATASET}' is {cell.get('cell_id')!r}, expected {CELL_ID!r}",
        )
    )

    genes = np.load(REFERENCE / "genes.npy", allow_pickle=True)
    checks.append(
        (
            "genes.npy",
            list(genes) == upstream_genes,
            f"{len(genes)} symbols, upstream order",
        )
    )

    for run in ("greedy", "sampled"):
        path = REFERENCE / run / "control_expr.npy"
        committed = np.load(path)
        checks.append(
            (
                f"{run}/control_expr.npy",
                np.array_equal(committed, upstream_control),
                f"sha256 {sha256(path)[:16]}, {committed.size} float32",
            )
        )

    path = REFERENCE / "k562_baseline.npy"
    committed_baseline = np.load(path)
    checks.append(
        (
            "k562_baseline.npy",
            np.array_equal(committed_baseline, upstream_baseline),
            "max(0, control + mean_delta_global)",
        )
    )

    print()
    failed = 0
    for name, ok, detail in checks:
        print(f"  {'OK  ' if ok else 'FAIL'} {name}: {detail}")
        failed += not ok

    print()
    if failed:
        print(f"{failed} check(s) failed: the committed reference no longer matches upstream.")
        return 1
    print("The committed reference reproduces exactly from upstream. See NOTICE for attribution.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
