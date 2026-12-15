"""Reproducible investigation of the k562 ExpressionDecoder's sign behaviour.

    python scripts/investigate_decoder.py            # writes the results file below
    python scripts/investigate_decoder.py --check    # recompute and compare, write nothing

Needs ``torch``, ``safetensors`` and ``huggingface_hub``. The decoder files are downloaded
from ``google/cellgemma-e4b`` at the pinned revision (about 0.6 MB, not gated); with
``HF_HUB_OFFLINE=1`` a cached copy is used and nothing is downloaded. Their sha256 must
match the pinned values, or the script stops. It only reads the committed prediction
files in ``benchmarks/gpu_reference`` and never changes them; CellGemma itself is not run.

Experiments (results in ``benchmarks/decoder_investigation/k562_myc_cell0.json``):

1. Reproduction: the notebook's decoder rebuilt on CPU reproduces each run's committed
   ``predicted_expr.npy`` from its tokens.
2. Sign agreement between each token and its decoded residual, with the notebook's
   ``is_up`` encoding and, as a diagnostic only, with the flag flipped.
3. The decoder's training-input statistics, read from its first BatchNorm layer, and
   how far this run's features (list lengths, ranks) lie from them.
4. Counterfactual list lengths: each run's own 25 genes, at their own within-direction
   ranks and baselines, decoded as if the lists were longer. Greedy decoding is
   deterministic, so a longer greedy generation would begin with the same 25 tokens and
   only the two list-length features would differ for them. The lengths of a full
   prediction for this cell are unknown, so a range is swept.
5. Whole-list profile: at training-range lengths, the share of decoded residuals whose
   sign matches the flag at positions from the top to the bottom of each list.
6. A decoder-free check: for which tokens the sign of the dataset-wide mean shift is the
   same as the token's sign, in which case the direction relative to the untreated
   control follows from the token alone.

Synthetic inputs show how the decoder responds; they are not predictions. Agreement of
signs would not make decoded magnitudes trustworthy. See docs/decoder-direction-caveat.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.pipelines.perturbation import (  # noqa: E402
    CELLGEMMA_MODEL_ID,
    CELLGEMMA_REVISION,
    GPU_REFERENCE,
    K562_DECODER_SHA256,
)

RESULTS = GPU_REFERENCE.parent / "decoder_investigation" / "k562_myc_cell0.json"
RUNS = ("greedy", "sampled")
TASK_ONE_HOT = [0.0] * 7 + [1.0]  # the notebook's `mean_global` residual task
SWEEP_LENGTHS = (25, 50, 100, 200, 400, 800, 1600, 3200)
SWEEP_UP_SHARE = 0.62  # the share of is_up=1 rows in training (BatchNorm running mean)
PROFILE_LENGTHS = (200, 800, 1600, 3200)
PROFILE_POSITIONS = (0.0, 0.05, 0.1, 0.25, 0.5, 0.75, 0.95)  # fraction down the list
FEATURES = ("is_up", "rank_within_direction", "n_up", "n_down")


def r4(x: float) -> float:
    return round(float(x), 4)


def tokens(run: str) -> list[str]:
    return (GPU_REFERENCE / run / "generated_text.txt").read_text(encoding="utf-8").split()


def genes_and_baseline() -> tuple[dict[str, int], np.ndarray]:
    genes = [str(g).upper() for g in np.load(GPU_REFERENCE / "genes.npy", allow_pickle=True)]
    return {g: i for i, g in enumerate(genes)}, np.load(GPU_REFERENCE / "k562_baseline.npy")


def mean_shift_implication(run: str) -> dict:
    """Decoder-free: tokens whose sign equals the sign of the mean shift for that gene.

    ``baseline = max(0, control + mean_delta)`` and ``predicted = baseline + residual``,
    so a residual and a mean shift of the same sign put the prediction on that side of
    the control. When they differ, the direction versus the control depends on
    magnitudes that the tokens do not carry.
    """
    index, baseline = genes_and_baseline()
    control = np.load(GPU_REFERENCE / run / "control_expr.npy")
    implied, undetermined = [], []
    for t in tokens(run):
        i = index[t[1:].upper()]
        shift = float(baseline[i] - control[i])
        same = shift != 0 and (shift > 0) == t.startswith("+")
        (implied if same else undetermined).append(t)
    return {"implied_vs_control": implied, "undetermined_vs_control": undetermined}


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_decoder():
    import safetensors.torch
    import torch.nn as nn
    from huggingface_hub import hf_hub_download

    files = {
        name: Path(
            hf_hub_download(
                CELLGEMMA_MODEL_ID, f"decoders/k562/{name}", revision=CELLGEMMA_REVISION
            )
        )
        for name in K562_DECODER_SHA256
    }
    for name, path in files.items():
        if sha256(path) != K562_DECODER_SHA256[name]:
            raise SystemExit(f"decoders/k562/{name} does not match its pinned sha256")

    class ExpressionDecoder(nn.Module):  # copied from the official notebook (cell 6)
        def __init__(self, input_dim: int, hidden_dims: list[int], max_exp_arg: float = 88.0):
            super().__init__()
            self.max_exp_arg = max_exp_arg
            self.bn0 = nn.BatchNorm1d(input_dim + 1)
            layers, d = [self.bn0], input_dim + 1
            for h in hidden_dims:
                layers += [nn.Linear(d, h), nn.ReLU()]
                d = h
            self.mlp = nn.Sequential(*layers, nn.Linear(d, 1))

        def forward(self, features, control_expression):
            import torch

            eps, ctrl = 1e-6, control_expression.view(-1, 1)
            x = self.mlp(torch.cat([features, ctrl], dim=1))
            ctrl_safe = ctrl - torch.where(x >= 0, eps, -eps)
            exp_term = (x / ctrl_safe).clamp(max=self.max_exp_arg)
            neg_delta = ctrl_safe * (torch.exp(exp_term) - 1.0)
            return torch.where(x > 0, x, neg_delta) + eps

    cfg = json.loads(files["config.json"].read_text(encoding="utf-8"))
    decoder = ExpressionDecoder(cfg["input_dim"], cfg["hidden_dims"])
    decoder.load_state_dict(safetensors.torch.load_file(str(files["model.safetensors"])))
    return decoder.eval()


def decode(decoder, rows: list[list[float]], baselines: list[float]) -> np.ndarray:
    import torch

    with torch.no_grad():
        out = decoder(
            torch.tensor(rows, dtype=torch.float32),
            torch.tensor(np.asarray(baselines, dtype=np.float32)),
        )
    return out.numpy().ravel()


def agreement(order: list[str], values: np.ndarray) -> int:
    """How many decoded residuals have the same sign as their token."""
    return int(sum((v > 0) == t.startswith("+") for t, v in zip(order, values, strict=True)))


def run_features(toks: list[str], flip: bool) -> tuple[list[str], list[list[float]]]:
    """The notebook's features (cell 14): within-direction rank, both list lengths."""
    up = [t[1:].upper() for t in toks if t.startswith("+")]
    down = [t[1:].upper() for t in toks if t.startswith("-")]
    order, rows = [], []
    for is_up, group in ((1.0, up), (0.0, down)):
        for rank, gene in enumerate(group):
            flag = 1.0 - is_up if flip else is_up
            rows.append([flag, float(rank), float(len(up)), float(len(down))] + TASK_ONE_HOT)
            order.append(("+" if is_up else "-") + gene)
    return order, rows


def investigate() -> dict:
    import torch

    decoder = load_decoder()
    index, baseline = genes_and_baseline()
    bn = decoder.bn0
    mean = bn.running_mean.tolist()
    sd = [v**0.5 for v in bn.running_var.tolist()]
    training = {name: {"mean": r4(mean[i]), "sd": r4(sd[i])} for i, name in enumerate(FEATURES)}
    training["baseline_expression"] = {"mean": r4(mean[-1]), "sd": r4(sd[-1])}
    up_share_from_lengths = mean[2] / (mean[2] + mean[3])

    runs = {}
    for run in RUNS:
        toks = tokens(run)
        order, rows = run_features(toks, flip=False)
        bases = [float(baseline[index[t[1:]]]) for t in order]
        notebook = decode(decoder, rows, bases)
        residual = np.zeros_like(baseline)
        residual[[index[t[1:]] for t in order]] = notebook
        committed = np.load(GPU_REFERENCE / run / "predicted_expr.npy")
        _, flipped_rows = run_features(toks, flip=True)
        flipped = decode(decoder, flipped_rows, bases)

        n_up = sum(t.startswith("+") for t in toks)
        runs[run] = {
            "tokens": len(toks),
            "n_up": n_up,
            "n_down": len(toks) - n_up,
            "strictly_alternating_signs": all(
                toks[i][0] != toks[i + 1][0] for i in range(len(toks) - 1)
            ),
            "reproduces_committed_predicted_expr": bool(
                np.allclose(baseline + residual, committed, atol=1e-4)
            ),
            "sign_agreement_notebook_encoding": agreement(order, notebook),
            "sign_agreement_is_up_flipped_diagnostic": agreement(order, flipped),
            "flipped_disagreements": [
                {"token": t, "baseline": r4(b), "residual": r4(v)}
                for t, b, v in zip(order, bases, flipped, strict=True)
                if (v > 0) != t.startswith("+")
            ],
            "feature_z_scores": {
                "n_up": r4((n_up - mean[2]) / sd[2]),
                "n_down": r4((len(toks) - n_up - mean[3]) / sd[3]),
                "max_rank": r4((max(r[1] for r in rows) - mean[1]) / sd[1]),
            },
            "residuals_notebook_encoding": {t: r4(v) for t, v in zip(order, notebook, strict=True)},
            "mean_shift_check": mean_shift_implication(run),
        }

    def lengths(total: int) -> tuple[int, int]:
        n_up = round(total * SWEEP_UP_SHARE)
        return n_up, total - n_up

    counterfactual = {}
    for run in RUNS:
        order, rows = run_features(tokens(run), flip=False)
        bases = [float(baseline[index[t[1:]]]) for t in order]
        series = []
        for total in SWEEP_LENGTHS:
            n_up, n_down = lengths(total)
            moved = [r[:2] + [float(n_up), float(n_down)] + r[4:] for r in rows]
            out = decode(decoder, moved, bases)
            series.append(
                {
                    "n_up": n_up,
                    "n_down": n_down,
                    "sign_agreement": agreement(order, out),
                    "of": len(order),
                }
            )
        counterfactual[run] = series

    greedy_bases = [float(baseline[index[t[1:].upper()]]) for t in tokens("greedy")]
    profile = []
    for total in PROFILE_LENGTHS:
        n_up, n_down = lengths(total)
        entry = {"n_up": n_up, "n_down": n_down, "positions": []}
        for position in PROFILE_POSITIONS:
            point = {"fraction_down_the_list": position}
            for flag, n, want_positive, key in (
                (1.0, n_up, True, "is_up_1_positive"),
                (0.0, n_down, False, "is_up_0_negative"),
            ):
                rank = float(round(position * (n - 1)))
                rows = [[flag, rank, float(n_up), float(n_down)] + TASK_ONE_HOT] * len(greedy_bases)
                out = decode(decoder, rows, greedy_bases)
                point[key] = r4(((out > 0) == want_positive).mean())
            entry["positions"].append(point)
        profile.append(entry)

    return {
        "model_id": CELLGEMMA_MODEL_ID,
        "revision": CELLGEMMA_REVISION,
        "decoder_files_sha256": K562_DECODER_SHA256,
        "environment": {"torch": torch.__version__, "numpy": np.__version__},
        "training_feature_statistics": training,
        "training_up_share": {
            "batchnorm_is_up_mean": r4(mean[0]),
            "from_mean_list_lengths": r4(up_share_from_lengths),
        },
        "runs": runs,
        "counterfactual_list_lengths": {
            "note": (
                "Each run's own genes, ranks and baselines; only n_up and n_down changed "
                f"(n_up = {SWEEP_UP_SHARE} of the total, the training share). Synthetic "
                "decoder inputs, not predictions."
            ),
            "runs": counterfactual,
        },
        "whole_list_profile": {
            "note": (
                "Share of the greedy run's 25 baseline values for which the decoded "
                "residual has the flag's sign, at a rank the given fraction of the way "
                "down a list of training-range length. Synthetic decoder inputs."
            ),
            "results": profile,
        },
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--check", action="store_true", help="compare with the results file")
    p.add_argument("--out", type=Path, default=RESULTS)
    args = p.parse_args(argv)
    results = investigate()
    text = json.dumps(results, indent=2) + "\n"
    if args.check:
        same = args.out.exists() and json.loads(args.out.read_text(encoding="utf-8")) == results
        print("results match" if same else f"results differ from {args.out}")
        return 0 if same else 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    for run, r in results["runs"].items():
        print(
            f"{run}: reproduces={r['reproduces_committed_predicted_expr']} "
            f"notebook {r['sign_agreement_notebook_encoding']}/{r['tokens']} "
            f"flipped {r['sign_agreement_is_up_flipped_diagnostic']}/{r['tokens']} "
            f"mean-shift implied {len(r['mean_shift_check']['implied_vs_control'])}/{r['tokens']}"
        )
    for run, series in results["counterfactual_list_lengths"]["runs"].items():
        print(
            f"{run} counterfactual lengths: "
            + ", ".join(
                f"{x['n_up'] + x['n_down']}:{x['sign_agreement']}/{x['of']}" for x in series
            )
        )
    for entry in results["whole_list_profile"]["results"]:
        print(
            f"profile {entry['n_up'] + entry['n_down']}: "
            + " ".join(
                f"{p['fraction_down_the_list']:.2f}:{p['is_up_1_positive']:.2f}/"
                f"{p['is_up_0_negative']:.2f}"
                for p in entry["positions"]
            )
        )
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
