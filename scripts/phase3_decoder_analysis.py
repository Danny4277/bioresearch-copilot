"""Phase 3: decoder behaviour on real prefixes, and a synthetic factorial probe.

    python scripts/phase3_decoder_analysis.py prefixes --run long8192
    python scripts/phase3_decoder_analysis.py factorial
    python scripts/phase3_decoder_analysis.py compare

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
    DUPLICATE_POLICIES,
    PHASE3,
    agreement,
    build_prompt_assets,
    compare_signed_lists,
    decode_occurrences,
    decode_rows,
    load_k562_decoder,
    notebook_vector_values,
    occurrence_rows,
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


DEPTHS = (25, 50, 128, 256, 512)
OCCURRENCE_COLUMNS = (
    "budget_tokens", "position", "token", "gene", "direction", "direction_rank",
    "occurrence", "first_occurrence", "n_up", "n_down", "baseline", "control",
    "residual", "predicted_expression", "change_vs_control", "decoder_free_change",
    "agrees_residual", "agrees_change_vs_control", "agrees_decoder_free",
)  # fmt: skip


def agreement_by_position(rows: list[dict], buckets: int = 4) -> dict:
    """Residual sign agreement in equal slices of each direction list, top first.

    Slices follow the decoder's within-direction rank, so repeats are counted where the
    notebook puts them.
    """
    out: dict = {}
    for key in ("up", "down"):
        sub = sorted((r for r in rows if r["direction"] == key), key=lambda r: r["direction_rank"])
        if not sub:
            out[key] = []
            continue
        groups = np.array_split(np.arange(len(sub)), min(buckets, len(sub)))
        out[key] = [
            {
                "slice": f"{n + 1}/{len(groups)}",
                "entries": int(len(g)),
                "agree": int(sum(sub[i]["agrees_residual"] for i in g)),
            }
            for n, g in enumerate(groups)
        ]
    return out


def policy_summaries(rows: list[dict], n_genes: int) -> dict:
    """Agreement under each documented duplicate policy (see DUPLICATE_POLICIES)."""
    first = [r for r in rows if r["first_occurrence"]]
    vector = notebook_vector_values(rows, n_genes)
    last_row = {}
    for r in sorted(rows, key=lambda r: (r["direction"] != "up", r["direction_rank"])):
        last_row[r["gene"]] = r
    nb = []
    for gene, value in vector.items():
        r = last_row[gene]
        change = r["baseline"] + value - r["control"]
        nb.append(
            {
                "agrees_residual": same_sign(r["token"], value),
                "agrees_change_vs_control": same_sign(r["token"], change),
                "agrees_decoder_free": r["agrees_decoder_free"],
            }
        )
    out = {}
    for name, sub in (("occurrence", rows), ("first_occurrence", first), ("notebook_vector", nb)):
        out[name] = {
            "definition": DUPLICATE_POLICIES[name],
            "token_vs_residual": agreement(sub, "agrees_residual"),
            "token_vs_change_vs_control": agreement(sub, "agrees_change_vs_control"),
            "token_vs_decoder_free_change": agreement(sub, "agrees_decoder_free"),
        }
    return out


def summarise_prefix(rows: list[dict], n_genes: int) -> dict:
    residual = np.array([r["residual"] for r in rows])
    change = np.array([r["change_vs_control"] for r in rows])
    predicted = np.array([r["predicted_expression"] for r in rows])
    first = [r for r in rows if r["first_occurrence"]]
    repeated_genes = {r["gene"] for r in rows if r["occurrence"] > 1}
    return {
        "entries": len(rows),
        "n_up": sum(r["direction"] == "up" for r in rows),
        "n_down": sum(r["direction"] == "down" for r in rows),
        "distinct_genes": len(first),
        "repeated_occurrences": len(rows) - len(first),
        "by_duplicate_policy": policy_summaries(rows, n_genes),
        "cumulative_by_generation_depth": {
            str(d): {
                "occurrence": agreement(rows[:d]),
                "first_occurrence": agreement([r for r in rows[:d] if r["first_occurrence"]]),
            }
            for d in DEPTHS
            if d <= len(rows)
        },
        "agreement_by_rank_position": agreement_by_position(rows),
        "residuals": describe(residual),
        "change_vs_control": describe(change),
        "predicted_expression_below_zero": [
            {"token": r["token"], "position": r["position"], "value": r["predicted_expression"]}
            for r in rows
            if r["predicted_expression"] < 0
        ],
        "non_finite_predicted_expression": int((~np.isfinite(predicted)).sum()),
        "repeated_gene_occurrences": [
            {
                k: (r4(r[k]) if isinstance(r[k], float) else r[k])
                for k in (
                    "token",
                    "position",
                    "direction_rank",
                    "occurrence",
                    "baseline",
                    "residual",
                    "change_vs_control",
                    "agrees_residual",
                )  # fmt: skip
            }
            for r in rows
            if r["gene"] in repeated_genes
        ],
    }


def write_occurrences_csv(path: Path, records: list[dict]) -> None:
    import csv

    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OCCURRENCE_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for rec in records:
            writer.writerow({k: (repr(v) if isinstance(v, float) else v) for k, v in rec.items()})


def cmd_prefixes(args) -> int:
    from transformers import AutoTokenizer

    run_dir = args.run if args.run.is_dir() else PHASE3 / str(args.run)
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    ids = json.loads((run_dir / "token_ids.json").read_text(encoding="utf-8"))["token_ids"]
    tokenizer = AutoTokenizer.from_pretrained(CELLGEMMA_MODEL_ID, revision=CELLGEMMA_REVISION)
    assets = build_prompt_assets()
    decoder = load_k562_decoder(args.allow_download)
    n_genes = len(assets.genes)

    def decode_fn(features, baselines):
        return decode_rows(decoder, features, baselines)

    budgets = [b for b in PREFIX_BUDGETS if b < len(ids)] + [len(ids)]
    prefixes, records, tracks = [], [], {}
    for budget in budgets:
        parsed = parse_signed_genes(prefix_text(ids, budget, tokenizer), assets.gene_index)
        entry = {
            "budget_tokens": budget,
            "is_full_sequence": budget == len(ids),
            "parsed": parsed.summary(),
        }
        if not parsed.order:
            prefixes.append(dict(entry, empty=True))
            continue
        rows = decode_occurrences(
            occurrence_rows(parsed.order),
            decode_fn,
            assets.gene_index,
            assets.baseline,
            assets.control,
        )
        records += [dict(r, budget_tokens=budget) for r in rows]
        for r in rows:
            tracks.setdefault(f"{r['token']}#{r['occurrence']}", {})[str(budget)] = {
                "position": r["position"],
                "direction_rank": r["direction_rank"],
                "residual": r4(r["residual"]),
                "agrees_residual": r["agrees_residual"],
            }
        prefixes.append(dict(entry, decoded=summarise_prefix(rows, n_genes)))

    reference = (
        Path(__file__).resolve().parents[1] / "benchmarks" / "gpu_reference" / "greedy"
    ) / "generated_text.txt"
    reference_tokens = reference.read_text(encoding="utf-8").split()
    full = parse_signed_genes(prefix_text(ids, len(ids), tokenizer), assets.gene_index)
    full_rows = [r for r in records if r["budget_tokens"] == len(ids)]
    ref_in_full = [
        next(r for r in full_rows if r["token"] == t and r["first_occurrence"])
        for t in reference_tokens
        if any(r["token"] == t for r in full_rows)
    ]

    repeated = sorted({k.split("#")[0] for k in tracks if not k.endswith("#1")})
    out = {
        "schema": "perturbevidence.phase3-decoder-analysis/2",
        "run": record["name"],
        "model_revision": CELLGEMMA_REVISION,
        "generated_tokens": len(ids),
        "termination": record.get("generation", {}).get("termination"),
        "duplicate_policies": DUPLICATE_POLICIES,
        "occurrences_file": "decoder_occurrences.csv",
        "prefix_budgets": budgets,
        "prefixes": prefixes,
        "vs_committed_reference": dict(
            compare_signed_lists(full.order[:25], reference_tokens),
            first_list="this run, first 25 entries",
            second_list="benchmarks/gpu_reference/greedy",
            reference_tokens_in_full_decode=agreement(ref_in_full),
        ),
        "tracking_by_occurrence": {
            "note": (
                "Keyed by signed token and occurrence number (#1 first, #2 the repeat), "
                "so a repeated gene never overwrites its earlier entry. Each value is the "
                "decoded residual of that occurrence at that prefix budget; both list "
                "lengths are decoder features, so residuals move as the list grows."
            ),
            "reference_genes_first_occurrence": {
                f"{t}#1": tracks[f"{t}#1"] for t in reference_tokens if f"{t}#1" in tracks
            },
            "repeated_genes": {
                f"{token}#{n}": tracks[f"{token}#{n}"]
                for token in repeated
                for n in (1, 2, 3)
                if f"{token}#{n}" in tracks
            },
        },
    }

    write_occurrences_csv(run_dir / "decoder_occurrences.csv", records)
    path = run_dir / "decoder_analysis.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for p in prefixes:
        if p.get("empty"):
            continue
        d = p["decoded"]
        occ = d["by_duplicate_policy"]["occurrence"]
        print(
            f"budget {p['budget_tokens']:>5}: {d['entries']:>4} entries, "
            f"{d['distinct_genes']} distinct ({d['n_up']}+/{d['n_down']}-) residual-agree "
            f"{occ['token_vs_residual']['agree']}/{d['entries']}, vs-control "
            f"{occ['token_vs_change_vs_control']['agree']}/{d['entries']}"
        )
    print(f"wrote {path} and {run_dir / 'decoder_occurrences.csv'} ({len(records)} rows)")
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


def cmd_compare(args) -> int:
    """Reproduction measures between the committed reference and the Phase 3 runs."""
    assets = build_prompt_assets()
    repo = Path(__file__).resolve().parents[1]

    def entries(path: Path) -> list[str]:
        return parse_signed_genes(path.read_text(encoding="utf-8"), assets.gene_index).order

    def ids(run: str) -> list[int]:
        path = PHASE3 / run / "token_ids.json"
        return json.loads(path.read_text(encoding="utf-8"))["token_ids"]

    ref = entries(repo / "benchmarks" / "gpu_reference" / "greedy" / "generated_text.txt")
    b50 = entries(PHASE3 / "baseline50_mps" / "generated_text.txt")
    long_ = entries(PHASE3 / "long8192_mps" / "generated_text.txt")
    rep = entries(PHASE3 / "long_repeat_mps" / "generated_text.txt")
    out = {
        "schema": "perturbevidence.phase3-reproduction/1",
        "note": (
            "Each measure is reported separately: an exact common prefix, positional "
            "signed agreement, gene-set overlap and rank correlation answer different "
            "questions. The reference generation configuration and software stack were "
            "not fully recorded, so cross-configuration differences are not attributed "
            "to a single cause."
        ),
        "cross_configuration": {
            "reference_T4_vs_baseline50_mps": compare_signed_lists(ref, b50),
            "reference_T4_vs_long8192_mps_first_25": compare_signed_lists(ref, long_[:25]),
        },
        "same_configuration": {
            "baseline50_mps_vs_long8192_mps_first_25": dict(
                compare_signed_lists(b50, long_[:25]),
                token_ids_identical=ids("baseline50_mps") == ids("long8192_mps")[:50],
            ),
            "long8192_mps_vs_long_repeat_mps": dict(
                compare_signed_lists(long_, rep),
                token_ids_identical=ids("long8192_mps") == ids("long_repeat_mps"),
            ),
        },
    }
    path = PHASE3 / "reproduction_comparison.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for group in ("cross_configuration", "same_configuration"):
        for name, c in out[group].items():
            print(
                f"{name}: identical={c['identical']} common-prefix={c['common_prefix_entries']} "
                f"positional={c['positional_signed_agreement']} overlap={c['gene_set_overlap']} "
                f"spearman={c['rank_spearman_shared_genes']}"
            )
    print(f"wrote {path}")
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
    cmp_ = sub.add_parser("compare", help="reproduction measures across the Phase 3 runs")
    cmp_.set_defaults(func=cmd_compare)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
