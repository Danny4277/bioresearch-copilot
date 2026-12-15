"""Phase 3: decoder behaviour on real prefixes, and a synthetic factorial probe.

    python scripts/phase3_decoder_analysis.py prefixes --run long8192
    python scripts/phase3_decoder_analysis.py factorial

``prefixes`` takes one generated run (``benchmarks/phase3/<name>/``), cuts it at
several token budgets, and for each prefix runs the official pinned k562 decoder with
the notebook's own direction flags — never reversed. It measures, separately:

* token sign vs decoded residual sign;
* token sign vs predicted change against the untreated control
  (``baseline + residual − control``, which also carries the dataset mean shift);
* agreement by rank position, for the ``+`` and ``−`` lists separately;
* zero and non-finite residuals, and any predicted expression below zero;
* residual magnitude distributions;
* how the first genes' residuals move as more genes are included.

``factorial`` varies total list length, ``+``/``−`` composition, within-direction rank
and baseline expression independently, so length effects can be told apart from
composition effects. Those inputs are synthetic feature probes, not predictions.

Sign agreement is not evidence of biological accuracy, and nothing here changes the
production decoder, the committed reference runs or the v0.1.3 caveats.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from phase3_lib import (  # noqa: E402
    CELLGEMMA_MODEL_ID,
    CELLGEMMA_REVISION,
    PHASE3,
    build_prompt_assets,
    decode_rows,
    load_k562_decoder,
    notebook_features,
    parse_signed_genes,
    prefix_text,
    r4,
    same_sign,
)

PREFIX_BUDGETS = (50, 256, 1024, 4096, 8192)
#: factorial grid (synthetic): totals, +share, rank fraction, baseline quantile
F_TOTALS = (25, 50, 100, 200, 400, 800, 1600, 3200)
F_UP_SHARES = (0.1, 0.3, 0.5, 0.62, 0.9)
F_RANK_FRACTIONS = (0.0, 0.1, 0.5, 0.9)
F_BASELINE_QUANTILES = (0.1, 0.5, 0.9)


def describe(values: np.ndarray) -> dict:
    v = np.asarray(values, dtype=float)
    finite = v[np.isfinite(v)]
    return {
        "n": int(v.size),
        "min": r4(finite.min()) if finite.size else None,
        "median": r4(np.median(finite)) if finite.size else None,
        "max": r4(finite.max()) if finite.size else None,
        "mean_abs": r4(np.abs(finite).mean()) if finite.size else None,
        "zero": int((v == 0).sum()),
        "non_finite": int((~np.isfinite(v)).sum()),
    }


def agreement_by_position(order: list[str], values: np.ndarray, buckets: int = 4) -> dict:
    """Sign agreement in equal slices of each direction list, top first."""
    out: dict = {}
    for sign, key in (("+", "up"), ("-", "down")):
        idx = [i for i, t in enumerate(order) if t.startswith(sign)]
        if not idx:
            out[key] = []
            continue
        groups = np.array_split(np.array(idx), min(buckets, len(idx)))
        out[key] = [
            {
                "slice": f"{n + 1}/{len(groups)}",
                "genes": int(len(g)),
                "agree": int(sum(same_sign(order[i], values[i]) for i in g)),
            }
            for n, g in enumerate(groups)
        ]
    return out


def analyse_prefix(decoder, assets, up: list[str], down: list[str]) -> dict:
    """Decode one gene list exactly as the notebook does and measure what came out."""
    order, rows = notebook_features(up, down)
    index = assets.gene_index
    positions = [index[t[1:]] for t in order]
    baselines = [float(assets.baseline[i]) for i in positions]
    residuals = decode_rows(decoder, rows, baselines)

    predicted = np.asarray(baselines) + residuals
    control = np.asarray([float(assets.control[i]) for i in positions])
    change_vs_control = predicted - control

    agree_residual = sum(same_sign(t, v) for t, v in zip(order, residuals, strict=True))
    agree_control = sum(same_sign(t, v) for t, v in zip(order, change_vs_control, strict=True))
    return {
        "n_up": len(up),
        "n_down": len(down),
        "genes": len(order),
        "sign_agreement_token_vs_residual": int(agree_residual),
        "sign_agreement_token_vs_change_vs_control": int(agree_control),
        "agreement_by_rank_position": agreement_by_position(order, residuals),
        "residuals": describe(residuals),
        "change_vs_control": describe(change_vs_control),
        "predicted_expression_below_zero": int((predicted < 0).sum()),
        "non_finite_predicted_expression": int((~np.isfinite(predicted)).sum()),
        "first_genes_residuals": {
            t: r4(v) for t, v in list(zip(order, residuals, strict=True))[:5]
        },
        "_order": order,
        "_residuals": residuals,
    }


def cmd_prefixes(args) -> int:
    from transformers import AutoTokenizer

    run_dir = args.run if args.run.is_dir() else PHASE3 / str(args.run)
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    ids = json.loads((run_dir / "token_ids.json").read_text(encoding="utf-8"))["token_ids"]
    tokenizer = AutoTokenizer.from_pretrained(CELLGEMMA_MODEL_ID, revision=CELLGEMMA_REVISION)
    assets = build_prompt_assets()
    decoder = load_k562_decoder(args.allow_download)

    budgets = [b for b in PREFIX_BUDGETS if b < len(ids)] + [len(ids)]
    prefixes, first_gene_tracks = [], {}
    for budget in budgets:
        text = prefix_text(ids, budget, tokenizer)
        parsed = parse_signed_genes(text, assets.gene_index)
        if not parsed.order:
            prefixes.append({"budget_tokens": budget, "parsed": parsed.summary(), "empty": True})
            continue
        result = analyse_prefix(decoder, assets, parsed.up, parsed.down)
        order, residuals = result.pop("_order"), result.pop("_residuals")
        for token, value in list(zip(order, residuals, strict=True)):
            first_gene_tracks.setdefault(token, {})[str(budget)] = r4(value)
        prefixes.append(
            {
                "budget_tokens": budget,
                "is_full_sequence": budget == len(ids),
                "parsed": parsed.summary(),
                "decoded": result,
            }
        )

    reference = (
        Path(__file__).resolve().parents[1] / "benchmarks" / "gpu_reference" / "greedy"
    ) / "generated_text.txt"
    reference_tokens = reference.read_text(encoding="utf-8").split()
    full = parse_signed_genes(prefix_text(ids, len(ids), tokenizer), assets.gene_index)
    first25 = full.order[:25]
    overlap = {t[1:] for t in first25} & {t[1:] for t in reference_tokens}
    tracked = [t for t in reference_tokens if t in first_gene_tracks][:25]

    out = {
        "schema": "perturbevidence.phase3-decoder-analysis/1",
        "run": record["name"],
        "model_revision": CELLGEMMA_REVISION,
        "generated_tokens": len(ids),
        "termination": record.get("generation", {}).get("termination"),
        "prefix_budgets": budgets,
        "prefixes": prefixes,
        "vs_committed_reference": {
            "reference": "benchmarks/gpu_reference/greedy",
            "reference_signed_genes": len(reference_tokens),
            "token_prefix_identical": first25[: len(reference_tokens)] == reference_tokens,
            "first_25_exact_signed_matches": sum(
                a == b for a, b in zip(first25, reference_tokens, strict=False)
            ),
            "gene_overlap_first_25": len(overlap),
            "rank_agreement_spearman": None,
        },
        "first_genes_residual_drift": {
            "note": (
                "Decoded residual of each reference gene at each prefix budget: the "
                "decoder's features include both list lengths, so a gene's residual "
                "changes as more genes are generated."
            ),
            "by_token": {t: first_gene_tracks[t] for t in tracked},
        },
    }
    if len(first25) >= 2 and overlap:
        ranks_new = {t[1:]: i for i, t in enumerate(first25)}
        ranks_ref = {t[1:]: i for i, t in enumerate(reference_tokens)}
        shared = sorted(overlap)
        a = np.array([ranks_new[g] for g in shared], dtype=float)
        b = np.array([ranks_ref[g] for g in shared], dtype=float)
        if len(shared) >= 3 and a.std() and b.std():
            ra = np.argsort(np.argsort(a)).astype(float)
            rb = np.argsort(np.argsort(b)).astype(float)
            out["vs_committed_reference"]["rank_agreement_spearman"] = r4(np.corrcoef(ra, rb)[0, 1])
            out["vs_committed_reference"]["shared_genes_ranked"] = len(shared)

    path = run_dir / "decoder_analysis.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for p in prefixes:
        if p.get("empty"):
            continue
        d = p["decoded"]
        print(
            f"budget {p['budget_tokens']:>5}: {d['genes']:>4} genes "
            f"({d['n_up']}+/{d['n_down']}-) residual-agree "
            f"{d['sign_agreement_token_vs_residual']}/{d['genes']}, "
            f"vs-control {d['sign_agreement_token_vs_change_vs_control']}/{d['genes']}"
        )
    print(f"wrote {path}")
    return 0


def cmd_factorial(args) -> int:
    """Synthetic probe: vary length, composition, rank and baseline independently."""
    assets = build_prompt_assets()
    decoder = load_k562_decoder(args.allow_download)
    positive = assets.baseline[assets.baseline > 0]
    baseline_levels = {
        f"q{int(q * 100)}": float(np.quantile(positive, q)) for q in F_BASELINE_QUANTILES
    }

    cells = []
    for total in F_TOTALS:
        for share in F_UP_SHARES:
            n_up = max(1, min(total - 1, round(total * share)))
            n_down = total - n_up
            for fraction in F_RANK_FRACTIONS:
                rows, meta = [], []
                for name, value in baseline_levels.items():
                    for is_up, n in ((1.0, n_up), (0.0, n_down)):
                        rank = float(round(fraction * (n - 1)))
                        rows.append([is_up, rank, float(n_up), float(n_down)] + [0.0] * 7 + [1.0])
                        meta.append((name, value, is_up, rank))
                values = decode_rows(decoder, rows, [m[1] for m in meta])
                for (name, value, is_up, rank), residual in zip(meta, values, strict=True):
                    cells.append(
                        {
                            "total": total,
                            "up_share": share,
                            "n_up": n_up,
                            "n_down": n_down,
                            "direction": "up" if is_up else "down",
                            "rank_fraction": fraction,
                            "rank": rank,
                            "baseline_level": name,
                            "baseline": r4(value),
                            "residual": r4(residual),
                            "sign_matches_direction": bool(
                                same_sign("+" if is_up else "-", float(residual))
                            ),
                        }
                    )

    def share_matching(**where) -> dict:
        sub = [c for c in cells if all(c[k] == v for k, v in where.items())]
        return {
            "cells": len(sub),
            "share_sign_matches": r4(np.mean([c["sign_matches_direction"] for c in sub]))
            if sub
            else None,
        }

    out = {
        "schema": "perturbevidence.phase3-factorial/1",
        "model_id": CELLGEMMA_MODEL_ID,
        "revision": CELLGEMMA_REVISION,
        "note": (
            "Synthetic decoder inputs, not CellGemma predictions: each cell is one "
            "feature vector fed to the pinned k562 decoder. Baseline levels are "
            "quantiles of the real k562 mean-shift baseline over positive genes."
        ),
        "factors": {
            "total_list_length": list(F_TOTALS),
            "up_share": list(F_UP_SHARES),
            "rank_fraction": list(F_RANK_FRACTIONS),
            "baseline_quantiles": baseline_levels,
        },
        "marginals": {
            "by_total_length": {
                str(t): share_matching(total=t, rank_fraction=0.0) for t in F_TOTALS
            },
            "by_up_share_at_total_200": {
                str(s): share_matching(total=200, up_share=s, rank_fraction=0.0)
                for s in F_UP_SHARES
            },
            "by_up_share_at_total_25": {
                str(s): share_matching(total=25, up_share=s, rank_fraction=0.0) for s in F_UP_SHARES
            },
            "by_rank_fraction_at_total_800": {
                str(f): share_matching(total=800, rank_fraction=f) for f in F_RANK_FRACTIONS
            },
            "by_baseline_level_at_total_200": {
                b: share_matching(total=200, baseline_level=b, rank_fraction=0.0)
                for b in baseline_levels
            },
            "by_direction_at_total_200": {
                d: share_matching(total=200, direction=d, rank_fraction=0.0) for d in ("up", "down")
            },
        },
        "cells": cells,
    }
    PHASE3.mkdir(parents=True, exist_ok=True)
    path = PHASE3 / "decoder_factorial.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("share of synthetic cells whose residual sign matches the direction flag:")
    for name, table in out["marginals"].items():
        print(f"  {name}: " + ", ".join(f"{k}={v['share_sign_matches']}" for k, v in table.items()))
    print(f"wrote {path} ({len(cells)} cells)")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--allow-download", action="store_true", help="allow fetching pinned decoder")
    sub = p.add_subparsers(dest="command", required=True)
    pre = sub.add_parser("prefixes", help="analyse prefixes of one generated run")
    pre.add_argument("--run", type=Path, required=True)
    pre.set_defaults(func=cmd_prefixes)
    fac = sub.add_parser("factorial", help="synthetic factorial probe of the decoder")
    fac.set_defaults(func=cmd_factorial)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
