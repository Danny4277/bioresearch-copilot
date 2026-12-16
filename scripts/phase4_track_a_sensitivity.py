"""Phase 4 Track A sensitivity analyses. Additive: the frozen results are not touched.

    python scripts/phase4_track_a_sensitivity.py --dataset <the figshare h5ad>

Writes ``benchmarks/phase4/track_a_sensitivity.json``. Everything here is a *sensitivity
or reconciliation* analysis of the figures in ``track_a_biological_consistency.json``,
which is left exactly as first measured.

Four distinct quantities get confused if they are all called "the mean shift". They are
kept apart here and never summed:

1. ``measured_change_vs_control`` — the MYC row minus the mean of the 97 core-control
   rows, in this dataset.
2. ``measured_mean_shift`` — the mean over this dataset's 2,176 targeting rows: the
   dataset's own average perturbation response. Note that the MYC row is one of those
   2,176, so it contributes to its own baseline; the leave-MYC-out check below measures
   how much that matters.
3. ``measured_residual`` — quantity 1 minus quantity 2. This is what a signed token is
   taken to predict.
4. ``cellgemma_baseline_minus_control`` — the model's own shipped vector, computed as
   ``max(0, control + mean_delta_global) − control``. It is **clipped**: wherever
   ``control + mean_delta_global < 0`` it equals ``−control`` rather than
   ``mean_delta_global``, so it is not the same vector as the model's raw
   ``mean_delta_global``, and it is not quantity 2 either. The frozen paired comparison
   uses *this* vector, not the measured mean shift.

Two corrections to statements made earlier:

* A mean-shift sign is **not** expected to agree with residual signs at chance level "by
  construction". The residual has zero mean *across the dataset's perturbations for a
  given gene*, which says nothing about the sign balance of the residuals of one
  perturbation across genes, and nothing about how a different vector (quantity 4)
  correlates with them. Both are measured below instead of asserted.
* The random baseline in the frozen results re-draws genes **and** permutes signs, so it
  mixes gene selection with direction assignment. A sign-only permutation on the same 437
  genes is added here, which isolates direction assignment.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
PHASE4 = ROOT / "benchmarks" / "phase4"
MYC_ROW = "5374_MYC_P1P2_ENSG00000136997"
DRAWS = 1000
SEED = 20261216


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--dataset", type=Path, required=True)
    p.add_argument("--out", type=Path, default=PHASE4 / "track_a_sensitivity.json")
    args = p.parse_args(argv)
    if not args.dataset.is_file():
        raise SystemExit(f"dataset not found: {args.dataset}")

    from phase3_lib import CONTEXT, build_prompt_assets, hub_json, parse_signed_genes
    from phase4_track_a import load_measured, map_genes  # the frozen loaders, unchanged

    assets = build_prompt_assets()
    measured = load_measured(args.dataset)
    mapping = map_genes(measured, assets.genes)
    index = mapping["index"]

    long_text = (ROOT / "benchmarks" / "phase3" / "long8192_mps" / "generated_text.txt").read_text(
        encoding="utf-8"
    )
    # First occurrence per gene, exactly as the frozen script does it, so the gene set
    # here is the same 437 and the figures are comparable.
    seen: set[str] = set()
    entries: list[tuple[str, str]] = []
    for token in parse_signed_genes(long_text, assets.gene_index).order:
        gene = token[1:]
        if gene not in seen:
            seen.add(gene)
            entries.append((token, gene))
    eligible = [(t, g) for t, g in entries if g in index]
    positions = np.array([index[g] for _, g in eligible])
    token_signs = np.array([1.0 if t.startswith("+") else -1.0 for t, _ in eligible])

    residual = measured["residual"][positions]
    change = measured["change_vs_control"][positions]
    truth = np.sign(residual)

    # --- quantity 4, and how far clipping moves it from the raw mean_delta_global ---
    deltas = hub_json(f"decoders/{CONTEXT['decoder']}/mean_delta_global.json")
    raw_delta = {g: float(deltas[g]) for g in assets.genes}
    clipped = {g: float(assets.baseline[i] - assets.control[i]) for i, g in enumerate(assets.genes)}
    genes = [g for _, g in eligible]
    raw_vec = np.array([raw_delta[g] for g in genes])
    clip_vec = np.array([clipped[g] for g in genes])
    clipped_here = raw_vec != clip_vec
    sign_changed = np.sign(raw_vec) != np.sign(clip_vec)

    result: dict = {
        "schema": "perturbevidence.phase4-track-a-sensitivity/1",
        "relationship_to_frozen_results": (
            "Additive. benchmarks/phase4/track_a_biological_consistency.json is unchanged; "
            "nothing here replaces a frozen figure. Where a number below restates a frozen "
            "one it is reproduced from the same data, not re-derived differently."
        ),
        "framing": (
            "This is a training-family consistency check, not independent biological "
            "validation. CellGemma's training data includes the Nadig & Replogle "
            "Perturb-seq K562 CRISPRi family that this dataset belongs to."
        ),
        "gene_set": {
            "genes": len(eligible),
            "note": "the 437 measurable genes of the full-length prediction, as frozen",
        },
        "the_four_quantities": {
            "measured_change_vs_control": "MYC row minus the mean of the 97 core-control rows",
            "measured_mean_shift": (
                "mean over this dataset's 2,176 targeting rows; the MYC row is one of them"
            ),
            "measured_residual": "change_vs_control minus measured_mean_shift",
            "cellgemma_baseline_minus_control": (
                "max(0, control + mean_delta_global) - control; clipped, and distinct from "
                "both mean_delta_global and measured_mean_shift"
            ),
            "which_the_frozen_paired_baseline_used": "cellgemma_baseline_minus_control",
        },
        "clipping_of_the_cellgemma_vector": {
            "genes_where_clipping_changes_the_value": int(clipped_here.sum()),
            "genes_where_clipping_changes_the_sign": int(sign_changed.sum()),
            "share_changed": round(float(clipped_here.mean()), 4),
            "spearman_raw_vs_clipped": None,
            "note": (
                "Where control + mean_delta_global < 0 the baseline is floored at 0, so the "
                "effective vector is -control there. This is why 'CellGemma's mean shift' "
                "and 'mean_delta_global' are not interchangeable names."
            ),
        },
    }

    def spearman(a: np.ndarray, b: np.ndarray) -> float | None:
        if len(set(a.tolist())) <= 1 or len(set(b.tolist())) <= 1:
            return None
        ra = np.argsort(np.argsort(a)).astype(float)
        rb = np.argsort(np.argsort(b)).astype(float)
        ra -= ra.mean()
        rb -= rb.mean()
        denominator = float(np.sqrt((ra**2).sum() * (rb**2).sum()))
        return round(float((ra * rb).sum() / denominator), 4) if denominator else None

    result["clipping_of_the_cellgemma_vector"]["spearman_raw_vs_clipped"] = spearman(
        raw_vec, clip_vec
    )

    # --- what the residual signs actually look like, rather than assumed ---
    result["residual_sign_balance"] = {
        "positive": int((residual > 0).sum()),
        "negative": int((residual < 0).sum()),
        "zero": int((residual == 0).sum()),
        "share_positive": round(float((residual > 0).mean()), 4),
        "note": (
            "Measured, not assumed. A residual that averages to zero over perturbations "
            "for a gene does not imply balanced signs over genes for one perturbation. "
            "Any claim that a fixed-sign baseline must score near 0.5 against these "
            "residuals would have to start from this distribution, and it is not balanced."
        ),
        "majority_class_share": round(float(max((residual > 0).mean(), (residual < 0).mean())), 4),
        "majority_class_reading": (
            "A constant all-negative prediction would score this share against the "
            "residual, before any model is involved. It is the floor the 0.744 figure "
            "should be read against, alongside the paired comparison."
        ),
    }

    # --- reconciliation of the net +11 ---
    base_signs = np.sign(clip_vec)
    pred_right = token_signs == truth
    base_right = base_signs == truth
    undefined = base_signs == 0
    disagree = (token_signs != base_signs) & ~undefined
    repeats = (token_signs == base_signs) & ~undefined
    result["reconciliation_of_the_net_gain"] = {
        "prediction_correct": int(pred_right.sum()),
        "baseline_correct": int(base_right.sum()),
        "net_gain": int(pred_right.sum() - base_right.sum()),
        "decomposition": {
            "among_the_18_opposite_direction_cases": {
                "cases": int(disagree.sum()),
                "prediction_correct": int(pred_right[disagree].sum()),
                "baseline_correct": int(base_right[disagree].sum()),
                "net": int(pred_right[disagree].sum() - base_right[disagree].sum()),
                "note": "Exactly one of the two is correct on each, so these net out "
                "to prediction minus baseline directly.",
            },
            "among_the_7_cases_where_the_baseline_has_no_direction": {
                "cases": int(undefined.sum()),
                "prediction_correct": int(pred_right[undefined].sum()),
                "baseline_correct": int(base_right[undefined].sum()),
                "net": int(pred_right[undefined].sum() - base_right[undefined].sum()),
                "note": "The baseline sign is 0, which can never equal a non-zero "
                "measured sign, so every correct prediction here is a gain. This is a "
                "gain over a baseline that declines to answer, not over a wrong answer.",
            },
            "among_the_412_cases_where_the_prediction_repeats_the_baseline": {
                "cases": int(repeats.sum()),
                "prediction_correct": int(pred_right[repeats].sum()),
                "baseline_correct": int(base_right[repeats].sum()),
                "net": 0,
                "note": "Identical by construction; contributes nothing either way.",
            },
        },
        "check": "18-case net + 7-case net + 0 == net_gain",
    }
    decomposition = result["reconciliation_of_the_net_gain"]["decomposition"]
    total = (
        decomposition["among_the_18_opposite_direction_cases"]["net"]
        + decomposition["among_the_7_cases_where_the_baseline_has_no_direction"]["net"]
    )
    result["reconciliation_of_the_net_gain"]["check_passes"] = bool(
        total == result["reconciliation_of_the_net_gain"]["net_gain"]
    )

    # --- random-sign permutation on the SAME genes (direction assignment only) ---
    rng = np.random.default_rng(SEED)
    keep = residual != 0
    permuted = []
    for _ in range(DRAWS):
        signs = token_signs.copy()
        rng.shuffle(signs)
        permuted.append(float((np.sign(residual[keep]) == signs[keep]).mean()))
    permuted_arr = np.array(permuted)
    observed = float((truth[keep] == token_signs[keep]).mean())
    result["baseline_sign_permutation_same_genes"] = {
        "what_varies": "direction assignment only; the gene set is held fixed",
        "contrast_with_the_frozen_baseline": (
            "The frozen random_baseline_same_size_and_composition re-draws genes from the "
            "measurable universe AND permutes signs, so it varies selection and direction "
            "together. This one isolates direction."
        ),
        "draws": DRAWS,
        "seed": SEED,
        "genes": int(keep.sum()),
        "observed_share": round(observed, 4),
        "mean_share": round(float(permuted_arr.mean()), 4),
        "p05": round(float(np.quantile(permuted_arr, 0.05)), 4),
        "p95": round(float(np.quantile(permuted_arr, 0.95)), 4),
        "share_of_draws_at_or_above_observed": round(float((permuted_arr >= observed).mean()), 4),
        "note": (
            "A permutation keeps the number of + and - tokens fixed and reassigns them "
            "across the same genes, so it tests whether the prediction attaches its signs "
            "to the right genes. It is a reference distribution, not a significance test: "
            "genes are not independent."
        ),
    }

    # --- leave-MYC-out measured mean shift ---
    # Derived exactly from the frozen quantities, with no second read of the dataset and
    # no change to the frozen loader. With N targeting rows,
    #   mean_shift          = total/N - control
    #   mean_shift_without  = (total - myc_row)/(N-1) - control
    # and substituting change = myc_row - control gives
    #   mean_shift_without  = (N * mean_shift - change) / (N - 1).
    n_targeting = measured["n_targeting_rows"]
    if n_targeting <= 1:
        result["leave_myc_out_mean_shift"] = {"computed": False, "why": "too few targeting rows"}
    else:
        loo_shift = (n_targeting * measured["mean_shift"][positions] - change) / (n_targeting - 1)
        loo_residual = change - loo_shift
        loo_truth = np.sign(loo_residual)
        result["leave_myc_out_mean_shift"] = {
            "computed": True,
            "definition": (
                f"measured_mean_shift recomputed over the {n_targeting - 1} targeting rows "
                f"other than {MYC_ROW}, so the MYC row no longer contributes to its own "
                "baseline. Derived algebraically from the frozen quantities."
            ),
            "max_abs_change_in_the_mean_shift": round(
                float(np.abs(loo_shift - measured["mean_shift"][positions]).max()), 6
            ),
            "genes_whose_residual_sign_flips": int((loo_truth != truth).sum()),
            "prediction_correct_original": int(pred_right.sum()),
            "prediction_correct_leave_myc_out": int((token_signs == loo_truth).sum()),
            "share_original": round(float(pred_right.mean()), 4),
            "share_leave_myc_out": round(float((token_signs == loo_truth).mean()), 4),
            "note": (
                "One row out of 2,176 moves the mean shift very little, so this is a "
                "check that the headline is not an artifact of self-inclusion, not a "
                "different experiment."
            ),
        }

    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"clipping changes the value on {int(clipped_here.sum())} of {len(eligible)} genes")
    print(f"residual signs: {int((residual > 0).sum())}+ / {int((residual < 0).sum())}-")
    print(
        "net gain decomposition: "
        f"{decomposition['among_the_18_opposite_direction_cases']['net']} (18 cases) + "
        f"{decomposition['among_the_7_cases_where_the_baseline_has_no_direction']['net']} "
        f"(7 cases) = {result['reconciliation_of_the_net_gain']['net_gain']}"
    )
    print(
        "sign permutation: observed "
        f"{result['baseline_sign_permutation_same_genes']['observed_share']} vs mean "
        f"{result['baseline_sign_permutation_same_genes']['mean_share']}, "
        f"{result['baseline_sign_permutation_same_genes']['share_of_draws_at_or_above_observed']}"
        " of draws at or above"
    )
    if result.get("leave_myc_out_mean_shift", {}).get("computed"):
        print(f"leave-MYC-out: {result['leave_myc_out_mean_shift']['share_leave_myc_out']}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
