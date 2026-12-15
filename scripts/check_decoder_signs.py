"""Reproduce the k562 ExpressionDecoder step and compare its signs with CellGemma's tokens.

    python scripts/check_decoder_signs.py            # needs torch, safetensors, huggingface_hub

Downloads the decoder weights and mean deltas from ``google/cellgemma-e4b`` (not gated) at
the pinned revision ``CELLGEMMA_REVISION``,
rebuilds the official notebook's decoder (notebooks/01_cellgemma_inference.ipynb, cells
5 and 13), and checks it against ``benchmarks/gpu_reference/greedy``, which it only reads.
It then prints the residual signs, and the signs with the notebook's ``is_up`` flag
flipped, as a diagnostic. The flip is never applied to any stored output. The full,
reproducible investigation (why the signs disagree on this 25-gene list) is
scripts/investigate_decoder.py; see docs/decoder-direction-caveat.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.pipelines.perturbation import (  # noqa: E402
    CELLGEMMA_MODEL_ID,
    CELLGEMMA_REVISION,
    DEMO_RUN_DIR,
    GPU_REFERENCE,
    load_prediction,
)

MODEL_ID = CELLGEMMA_MODEL_ID
TASK_ONE_HOT = [0.0] * 7 + [1.0]  # the notebook's `mean_global` residual task


def main() -> int:
    import safetensors.torch
    import torch
    import torch.nn as nn
    from huggingface_hub import hf_hub_download

    def hub_json(name: str):
        with open(
            hf_hub_download(MODEL_ID, name, revision=CELLGEMMA_REVISION), encoding="utf-8"
        ) as f:
            return json.load(f)

    class ExpressionDecoder(nn.Module):  # copied from the official notebook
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
            eps, ctrl = 1e-6, control_expression.view(-1, 1)
            x = self.mlp(torch.cat([features, ctrl], dim=1))
            ctrl_safe = ctrl - torch.where(x >= 0, eps, -eps)
            exp_term = (x / ctrl_safe).clamp(max=self.max_exp_arg)
            neg_delta = ctrl_safe * (torch.exp(exp_term) - 1.0)
            return torch.where(x > 0, x, neg_delta) + eps

    genes = [str(g).upper() for g in np.load(GPU_REFERENCE / "genes.npy", allow_pickle=True)]
    index = {g: i for i, g in enumerate(genes)}
    ctrl = np.load(DEMO_RUN_DIR / "control_expr.npy")
    pred = np.load(DEMO_RUN_DIR / "predicted_expr.npy")
    mean = {
        k.upper(): float(v) for k, v in hub_json("decoders/k562/mean_delta_global.json").items()
    }
    baseline = np.maximum(0.0, ctrl + np.array([mean[g] for g in genes], dtype=np.float32))
    saved = np.load(GPU_REFERENCE / "k562_baseline.npy")
    print("baseline matches committed k562_baseline.npy:", np.allclose(baseline, saved, atol=1e-5))

    cfg = hub_json("decoders/k562/config.json")
    decoder = ExpressionDecoder(cfg["input_dim"], cfg["hidden_dims"])
    weights = hf_hub_download(
        MODEL_ID, "decoders/k562/model.safetensors", revision=CELLGEMMA_REVISION
    )
    decoder.load_state_dict(safetensors.torch.load_file(weights))
    decoder.eval()

    predictions, _ = load_prediction()
    up = [g.symbol for g in predictions.up]
    down = [g.symbol for g in predictions.down]

    def decode(flip: bool) -> tuple[list[int], np.ndarray]:
        feats, ctrl_vals, idx = [], [], []
        for is_up, group in ((1.0, up), (0.0, down)):
            for rank, gene in enumerate(group):
                flag = 1.0 - is_up if flip else is_up
                feats.append([flag, float(rank), float(len(up)), float(len(down))] + TASK_ONE_HOT)
                ctrl_vals.append(baseline[index[gene]])
                idx.append(index[gene])
        with torch.no_grad():
            out = decoder(torch.tensor(feats), torch.tensor(np.array(ctrl_vals, np.float32)))
        return idx, out.numpy().ravel()

    idx, deltas = decode(flip=False)
    residual = np.zeros_like(baseline)
    residual[idx] = deltas
    print(
        "reproduces committed predicted_expr.npy:",
        np.allclose(baseline + residual, pred, atol=1e-4),
    )
    _, flipped = decode(flip=True)
    tokens = [f"+{g}" for g in up] + [f"-{g}" for g in down]
    agree = sum((d > 0) == t.startswith("+") for d, t in zip(deltas, tokens, strict=True))
    agree_flip = sum((d > 0) == t.startswith("+") for d, t in zip(flipped, tokens, strict=True))
    print(f"residual sign agrees with token: {agree}/{len(tokens)} (as in the notebook)")
    print(
        f"residual sign agrees with token: {agree_flip}/{len(tokens)} (is_up flipped, diagnostic)"
    )
    for t, d, f in zip(tokens, deltas, flipped, strict=True):
        print(f"  {t:>10}  residual {d:+.3f}   flipped {f:+.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
