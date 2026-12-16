"""Shared pieces for the Phase 3 generation and decoder experiments.

Nothing here touches the production app, the committed reference runs or the
v0.1.3 artifacts. Everything is pinned to ``CELLGEMMA_REVISION``.

The prompt is rebuilt from the model repository's own ``controls_sample.json``,
``kg_sentences.json`` and ``decoders/k562/mean_delta_global.json`` exactly as the
official notebook builds it, and is checked against the committed reference
arrays before use: same gene order, same control cell, same mean-shift baseline.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.pipelines.perturbation import (  # noqa: E402
    CELLGEMMA_MODEL_ID,
    CELLGEMMA_REVISION,
    GPU_REFERENCE,
    K562_DECODER_SHA256,
)

PHASE3 = Path(__file__).resolve().parents[1] / "benchmarks" / "phase3"

#: The official notebook's fixed preamble (upstream, unchanged).
PROMPT_INSTRUCTION = (
    "Examine how the single-cell sample, captured in 'Source:', responds"
    " transcriptionally to the perturbation under the stated experimental"
    " conditions. You are given the dataset-wide average prediction in 'Mean"
    " Global prediction:' and you need to predict the residual from that mean"
    " to the true final expression."
)
TASK_ONE_HOT = [0.0] * 7 + [1.0]  # the notebook's ``mean_global`` residual task
TOP_K = 1000

#: The reference experimental context. Phase 3 keeps all of it fixed.
CONTEXT = {
    "dataset": "k562",
    "cell_index": 0,
    "cell_id": "GGGACCTGTCATGGCC-1",
    "perturbation_type": "CRISPRi knockdown",
    "perturbation_target": "MYC",
    "decoder": "k562",
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def hub_json(filename: str) -> dict:
    from huggingface_hub import hf_hub_download

    path = hf_hub_download(CELLGEMMA_MODEL_ID, filename, revision=CELLGEMMA_REVISION)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@dataclass
class PromptAssets:
    """The prompt and the arrays it was built from, checked against the reference."""

    prompt: str
    genes: list[str]
    control: np.ndarray
    baseline: np.ndarray
    matches_committed_reference: bool
    checks: dict

    @property
    def prompt_sha256(self) -> str:
        return sha256_bytes(self.prompt.encode("utf-8"))

    @property
    def gene_index(self) -> dict[str, int]:
        return {g: i for i, g in enumerate(self.genes)}


def top_genes_sentence(expr: np.ndarray, genes: list[str], top_k: int = TOP_K) -> str:
    """The notebook's ``build_source_sentence``: positive genes, highest first."""
    ranked = [genes[i] for i in np.argsort(expr)[::-1] if expr[i] > 0]
    return " ".join(ranked[:top_k])


def build_prompt_assets(strict: bool = True) -> PromptAssets:
    """Rebuild the reference MYC/K562 prompt and compare its inputs with the reference."""
    controls = hub_json("controls_sample.json")[CONTEXT["dataset"]]
    kg = hub_json("kg_sentences.json")
    deltas = hub_json(f"decoders/{CONTEXT['decoder']}/mean_delta_global.json")

    genes = [str(g).upper() for g in controls["genes"]]
    cell = controls["cells"][CONTEXT["cell_index"]]
    control = np.array(cell["expression"], dtype=np.float32)
    deltas = {k.upper(): float(v) for k, v in deltas.items()}
    baseline = np.maximum(0.0, control + np.array([deltas[g] for g in genes], dtype=np.float32))

    reference_genes = [
        str(g).upper() for g in np.load(GPU_REFERENCE / "genes.npy", allow_pickle=True)
    ]
    checks = {
        "gene_order_matches_reference": genes == reference_genes,
        "control_expression_matches_reference": bool(
            np.array_equal(control, np.load(GPU_REFERENCE / "greedy" / "control_expr.npy"))
        ),
        "baseline_matches_reference": bool(
            np.array_equal(baseline, np.load(GPU_REFERENCE / "k562_baseline.npy"))
        ),
        "cell_id_matches_reference": cell.get("cell_id") == CONTEXT["cell_id"],
    }
    ok = all(checks.values())
    if strict and not ok:
        raise SystemExit(f"prompt inputs differ from the committed reference: {checks}")

    prompt = (
        f"{PROMPT_INSTRUCTION}\n\n"
        f"Gene knockdown: {kg[CONTEXT['perturbation_target']].strip()}\n\n"
        f"Source: {top_genes_sentence(control, genes)}\n\n"
        f"Mean Global prediction: {top_genes_sentence(baseline, genes)}\n"
        "Target: "
    )
    return PromptAssets(prompt, genes, control, baseline, ok, checks)


def wrap_prompt(prompt: str) -> str:
    """Gemma 4 turn format, exactly as the official notebook wraps it."""
    return f"<bos><|turn>user\n{prompt}<turn|>\n<|turn>model\n"


# --------------------------------------------------------------------------- parsing


@dataclass
class ParsedPrediction:
    """A generated gene list, with every parsing problem recorded rather than dropped."""

    up: list[str] = field(default_factory=list)
    down: list[str] = field(default_factory=list)
    order: list[str] = field(default_factory=list)  # signed tokens, generation order
    malformed: list[str] = field(default_factory=list)  # no +/- prefix
    out_of_vocabulary: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)  # same gene, same direction, again
    contradictory: list[str] = field(default_factory=list)  # same gene, both directions
    empty_symbols: int = 0

    def summary(self) -> dict:
        return {
            "valid_signed_genes": len(self.order),
            "n_up": len(self.up),
            "n_down": len(self.down),
            "strictly_alternating_signs": all(
                self.order[i][0] != self.order[i + 1][0] for i in range(len(self.order) - 1)
            ),
            "malformed_tokens": self.malformed,
            "out_of_vocabulary_genes": self.out_of_vocabulary,
            "duplicate_genes": self.duplicates,
            "contradictory_genes": self.contradictory,
            "empty_symbols": self.empty_symbols,
        }


def parse_signed_genes(text: str, gene_index: dict[str, int]) -> ParsedPrediction:
    """Split generated text into signed genes, keeping every problem visible.

    The notebook keeps duplicates and contradictions silently; here they are kept in
    the lists (so the decoder features match the notebook) *and* recorded.
    """
    p = ParsedPrediction()
    seen: dict[str, str] = {}
    for token in text.split():
        if not token.startswith(("+", "-")):
            p.malformed.append(token)
            continue
        sign, symbol = token[0], token[1:].upper()
        if not symbol:
            p.empty_symbols += 1
            continue
        if symbol not in gene_index:
            p.out_of_vocabulary.append(token)
            continue
        if symbol in seen:
            (p.duplicates if seen[symbol] == sign else p.contradictory).append(token)
        else:
            seen[symbol] = sign
        (p.up if sign == "+" else p.down).append(symbol)
        p.order.append(token)
    return p


def prefix_text(token_ids: list[int], n_tokens: int, tokenizer) -> str:
    """Decode the first ``n_tokens`` ids, trimmed to whole signed genes.

    A signed gene is a sign piece plus a symbol piece, so an odd cut can leave a
    dangling sign. Trailing text that does not end a signed gene is dropped, and the
    caller is told how many ids were actually used.
    """
    text = tokenizer.decode(token_ids[:n_tokens], skip_special_tokens=True).strip()
    parts = text.split()
    if parts and parts[-1] in {"+", "-"}:
        parts = parts[:-1]
    return " ".join(parts)


# --------------------------------------------------------------------------- decoder


def load_k562_decoder(allow_download: bool = False):
    """The pinned k562 ExpressionDecoder, checksum-verified; cache-only by default."""
    from huggingface_hub import hf_hub_download

    files = {}
    for name in K562_DECODER_SHA256:
        try:
            files[name] = Path(
                hf_hub_download(
                    CELLGEMMA_MODEL_ID,
                    f"decoders/k562/{name}",
                    revision=CELLGEMMA_REVISION,
                    local_files_only=not allow_download,
                )
            )
        except Exception as e:
            how = (
                "the download failed"
                if allow_download
                else "it is not cached; rerun with --allow-download"
            )
            raise SystemExit(f"decoders/k562/{name}: {how} ({type(e).__name__})") from e
    for name, path in files.items():
        if sha256_file(path) != K562_DECODER_SHA256[name]:
            raise SystemExit(f"decoders/k562/{name} does not match its pinned sha256")

    import safetensors.torch
    import torch
    from torch import nn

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


def notebook_features(up: list[str], down: list[str]) -> tuple[list[str], list[list[float]]]:
    """The notebook's decoder features: direction, within-direction rank, both lengths."""
    order, rows = [], []
    for is_up, group in ((1.0, up), (0.0, down)):
        for rank, gene in enumerate(group):
            rows.append([is_up, float(rank), float(len(up)), float(len(down))] + TASK_ONE_HOT)
            order.append(("+" if is_up else "-") + gene)
    return order, rows


def decode_rows(decoder, rows: list[list[float]], baselines: list[float]) -> np.ndarray:
    import torch

    with torch.no_grad():
        out = decoder(
            torch.tensor(rows, dtype=torch.float32),
            torch.tensor(np.asarray(baselines, dtype=np.float32)),
        )
    return out.numpy().ravel()


def same_sign(token: str, value: float) -> bool:
    """Zero and non-finite residuals never count as agreeing with a token."""
    if not np.isfinite(value) or value == 0:
        return False
    return bool((value > 0) == token.startswith("+"))


def r4(x) -> float:
    return round(float(x), 4)


# --------------------------------------------------------------------------- occurrences
#
# A generated list can name the same gene more than once. The official notebook builds
# one decoder input row per *occurrence* (the repeat takes its own within-direction rank
# and counts towards both list lengths), then writes the decoded values into a per-gene
# vector with ``residual_vec[indices] = deltas``, where a repeated index keeps one of the
# written values. Analyses keyed by gene symbol silently collapse repeats, so everything
# below is kept per occurrence first and summarised under an explicit policy afterwards.

DUPLICATE_POLICIES = {
    "occurrence": "every generated entry, repeats included: the notebook's decoder input",
    "first_occurrence": "each gene once, at its first generated entry; used to track a "
    "gene across prefixes",
    "notebook_vector": "each gene once, holding the value the notebook's per-gene vector "
    "ends up with after numpy fancy assignment of repeated indices",
}


def occurrence_rows(order: list[str]) -> list[dict]:
    """One row per generated entry, in generation order, with the notebook's features."""
    counts = {"+": 0, "-": 0}
    seen: dict[str, int] = {}
    rows = []
    for position, token in enumerate(order, start=1):
        sign, gene = token[0], token[1:]
        seen[gene] = seen.get(gene, 0) + 1
        rows.append(
            {
                "position": position,
                "token": token,
                "gene": gene,
                "direction": "up" if sign == "+" else "down",
                "direction_rank": counts[sign],
                "occurrence": seen[gene],
                "first_occurrence": seen[gene] == 1,
            }
        )
        counts[sign] += 1
    for row in rows:
        row["n_up"], row["n_down"] = counts["+"], counts["-"]
    return rows


def occurrence_features(rows: list[dict]) -> list[list[float]]:
    return [
        [
            1.0 if r["direction"] == "up" else 0.0,
            float(r["direction_rank"]),
            float(r["n_up"]),
            float(r["n_down"]),
        ]
        + TASK_ONE_HOT
        for r in rows
    ]


def decode_occurrences(rows, decode_fn, gene_index, baseline, control) -> list[dict]:
    """Decode every occurrence; ``decode_fn(features, baselines) -> residuals``.

    The decoder is in eval mode (BatchNorm uses stored statistics), so each row is
    decoded independently and row order cannot change a value.
    """
    idx = [gene_index[r["gene"]] for r in rows]
    base = np.asarray([float(baseline[i]) for i in idx])
    ctrl = np.asarray([float(control[i]) for i in idx])
    residual = np.asarray(decode_fn(occurrence_features(rows), base.tolist()), dtype=float)
    out = []
    for r, b, c, v in zip(rows, base, ctrl, residual, strict=True):
        predicted = b + v
        out.append(
            dict(
                r,
                baseline=float(b),
                control=float(c),
                residual=float(v),
                predicted_expression=float(predicted),
                change_vs_control=float(predicted - c),
                decoder_free_change=float(b - c),
                agrees_residual=same_sign(r["token"], v),
                agrees_change_vs_control=same_sign(r["token"], predicted - c),
                agrees_decoder_free=same_sign(r["token"], b - c),
            )
        )
    return out


def notebook_vector_values(decoded: list[dict], n_genes: int) -> dict[str, float]:
    """What the notebook's per-gene residual vector holds, repeats included.

    Reproduces the notebook literally: rows in ``up`` then ``down`` order, then
    ``residual_vec[indices] = deltas``. numpy does not document which value a repeated
    index keeps, so this records what the installed numpy actually does.
    """
    ordered = sorted(decoded, key=lambda r: (r["direction"] != "up", r["direction_rank"]))
    genes = list(dict.fromkeys(r["gene"] for r in ordered))
    slot = {g: i for i, g in enumerate(genes)}
    vec = np.zeros(max(n_genes, len(genes)))
    vec[[slot[r["gene"]] for r in ordered]] = [r["residual"] for r in ordered]
    return {g: float(vec[slot[g]]) for g in genes}


def agreement(rows: list[dict], key: str = "agrees_residual") -> dict:
    return {"agree": int(sum(bool(r[key]) for r in rows)), "of": len(rows)}


def compare_signed_lists(a: list[str], b: list[str]) -> dict:
    """Separate measures of how two signed gene lists agree; none implies the others."""
    common = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        common += 1
    genes_a, genes_b = [t[1:] for t in a], [t[1:] for t in b]
    shared = [g for g in dict.fromkeys(genes_a) if g in set(genes_b)]
    out = {
        "entries": [len(a), len(b)],
        "identical": a == b,
        "common_prefix_entries": common,
        "positional_signed_agreement": sum(x == y for x, y in zip(a, b, strict=False)),
        "gene_set_overlap": len(shared),
        "signed_set_overlap": len(set(a) & set(b)),
        "rank_spearman_shared_genes": None,
    }
    for sign, key in (("+", "up"), ("-", "down")):
        la = [t[1:] for t in a if t[0] == sign]
        lb = [t[1:] for t in b if t[0] == sign]
        out[key] = {
            "lengths": [len(la), len(lb)],
            "same_membership": set(la) == set(lb),
            "same_order": la == lb,
            "only_in_first": [g for g in la if g not in set(lb)],
            "only_in_second": [g for g in lb if g not in set(la)],
        }
    if len(shared) >= 3:
        ra = np.array([genes_a.index(g) for g in shared], dtype=float)
        rb = np.array([genes_b.index(g) for g in shared], dtype=float)
        ra, rb = np.argsort(np.argsort(ra)), np.argsort(np.argsort(rb))
        out["rank_spearman_shared_genes"] = r4(np.corrcoef(ra, rb)[0, 1])
    return out
