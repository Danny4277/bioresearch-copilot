"""Phase 4 Track A: is the MYC/K562 prediction consistent with measured Perturb-seq?

    python scripts/phase4_track_a.py --dataset /path/to/K562_essential_normalized_bulk_01.h5ad

**This is a training-family consistency check, not independent validation.** The CellGemma
model card lists "Nadig & Replogle Perturb-seq" among its fine-tuning datasets, and this
file is from Replogle et al. 2022. Whether this MYC perturbation was held out for the
released checkpoint is unknown, so nothing here shows generalization.

What the measured values are
----------------------------
The figshare record describes ``*_normalized_bulk_01.h5ad`` as "gemgroup Z-normalized
pseudo-bulk expression data". Each value is therefore a per-gene z-score against controls
within a batch, averaged over the cells of one perturbation: a **signed, relative**
quantity in units of control standard deviations, not an expression level. Measured here:
the 97 ``core_control`` rows have a per-gene mean within 0.02 of zero, which is what a
control-centred quantity looks like.

Three measured quantities follow, and they answer different questions:

* ``change_vs_control`` — the MYC row minus the control mean. Directly comparable with a
  *direction against the untreated control*.
* ``mean_shift`` — the mean over all targeting perturbation rows: this dataset's own
  average perturbation response.
* ``residual`` — ``change_vs_control − mean_shift``: the perturbation-specific deviation
  from that average. This is the quantity a CellGemma **token** describes.

Comparing a token sign directly with ``change_vs_control`` would silently treat a residual
as a change against control, which is the error the project's own caveats warn about. The
tokens are therefore scored against ``residual``; the decoder-free implied direction is
scored against ``change_vs_control``; and both are reported.

Scales
------
Measured values are z-units against this dataset's controls. CellGemma's decoded values
are log1p-normalized expression from its own preprocessing. The two are not on a common
scale, so Pearson correlation, MAE and RMSE between them would be meaningless and are
**not** reported. Spearman is monotone-invariant and so is reported, as exploratory only.

Nothing here changes the application, the prediction artifacts or the dataset file.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

PHASE4 = ROOT / "benchmarks" / "phase4"
MYC_ROW = "5374_MYC_P1P2_ENSG00000136997"
#: Fixed before any result was looked at.
K_VALUES = (10, 25, 50, 100)
RANDOM_DRAWS = 1000
SEED = 20261216
DATASET = {
    "doi": "10.25452/figshare.plus.20029387",
    "figshare_file_id": 35780870,
    "file_name": "K562_essential_normalized_bulk_01.h5ad",
    "md5": "30496767641cd2e660ee6ecb5baee132",
    "licence": "CC BY 4.0",
    "citation": (
        "Replogle JM, Saunders RA, Pogson AN, et al. Mapping information-rich "
        "genotype-phenotype landscapes with genome-scale Perturb-seq. Cell 185(14):"
        "2559-2575 (2022)."
    ),
    "values": "gemgroup Z-normalized pseudo-bulk (figshare record description)",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def md5_file(path: Path) -> str:
    h = hashlib.md5()  # noqa: S324 - matching figshare's published checksum, not security
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _col(group, key):
    """Read an h5ad column, resolving the legacy ``__categories`` encoding."""
    x = group[key][:]
    cats = group.get("__categories")
    if cats is not None and key in cats:
        return cats[key][:].astype(str)[x]
    if isinstance(x, np.ndarray) and x.dtype.kind in "SO":
        return x.astype(str)
    return x


def load_measured(path: Path) -> dict:
    """The measured MYC profile, its control centring and this dataset's mean shift."""
    import h5py

    with h5py.File(path, "r") as f:
        obs, var = f["obs"], f["var"]
        rows = _col(obs, obs.attrs["_index"])
        symbols = np.array([s.upper() for s in _col(var, "gene_name")])
        ensembl = _col(var, var.attrs["_index"])
        core_control = _col(obs, "core_control").astype(bool)
        non_targeting = np.array(["non-targeting" in s for s in rows])
        myc = int(np.where(rows == MYC_ROW)[0][0])
        x = f["X"]
        control = x[np.where(core_control)[0], :].mean(axis=0)
        targeting = np.where(~non_targeting)[0]
        # Read the targeting rows in blocks: the whole matrix is 2285 x 8563 floats.
        total = np.zeros(x.shape[1], dtype=np.float64)
        for start in range(0, len(targeting), 256):
            block = targeting[start : start + 256]
            total += x[np.sort(block), :].sum(axis=0)
        mean_shift = total / len(targeting) - control
        myc_row = np.asarray(x[myc, :], dtype=np.float64)
        meta = {
            key: float(_col(obs, key)[myc])
            for key in ("fold_expr", "control_expr", "num_cells_filtered", "energy_test_p_value")
        }
        meta["num_cells_unfiltered"] = float(_col(obs, "num_cells_unfiltered")[myc])
    change = myc_row - control
    return {
        "symbols": symbols,
        "ensembl": ensembl,
        "change_vs_control": change,
        "mean_shift": mean_shift,
        "residual": change - mean_shift,
        "row": MYC_ROW,
        "myc_meta": meta,
        "n_rows": int(len(rows)),
        "n_non_targeting_rows": int(non_targeting.sum()),
        "n_core_control_rows": int(core_control.sum()),
        "n_targeting_rows": int(len(targeting)),
        "control_centring_max_abs": float(np.abs(control).max()),
    }


def map_genes(measured: dict, cellgemma_genes: list[str]) -> dict:
    """Symbol mapping, with every ambiguity counted rather than resolved silently.

    CellGemma's gene axis carries symbols only (``genes.npy``), with no Ensembl IDs, so a
    verified ID-to-ID mapping is not possible from the committed artifacts; symbols are
    the only shared key. Measured symbols that appear more than once are dropped, because
    choosing one row would be arbitrary.
    """
    symbols = measured["symbols"]
    counts: dict[str, int] = {}
    for s in symbols:
        counts[s] = counts.get(s, 0) + 1
    duplicated = sorted(s for s, n in counts.items() if n > 1)
    index = {s: i for i, s in enumerate(symbols) if counts[s] == 1}
    predicted = set(cellgemma_genes)
    return {
        "measured_genes": int(len(symbols)),
        "measured_unique_symbols": int(len(index)),
        "duplicate_symbols_dropped": duplicated,
        "cellgemma_genes": len(cellgemma_genes),
        "shared_symbols": int(len(predicted & set(index))),
        "measured_not_in_cellgemma": int(len(set(index) - predicted)),
        "identifier_basis": "HGNC-style symbol (uppercase)",
        "ensembl_available": {"measured": True, "cellgemma": False},
        "limitation": (
            "CellGemma's committed gene axis has symbols only, so the join is by symbol "
            "and inherits symbol-version drift (for example AARS vs AARS1). Measured "
            "Ensembl IDs are recorded but cannot be matched against the prediction."
        ),
        "index": index,
    }


def spearman(a: np.ndarray, b: np.ndarray) -> float | None:
    """Rank correlation, or None when either side is constant (undefined)."""
    if len(a) < 3:
        return None
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    if ra.std() == 0 or rb.std() == 0:
        return None
    return round(float(np.corrcoef(ra, rb)[0, 1]), 4)


def directional(signs: np.ndarray, measured: np.ndarray) -> dict:
    """Agreement between predicted directions and a measured signed quantity.

    Predefined handling: a measured value of exactly zero is *undetermined* and is
    excluded from the denominator rather than counted as a miss; the count is reported.
    """
    zero = int((measured == 0).sum())
    keep = measured != 0
    if not keep.any():
        return {"agree": 0, "of": 0, "share": None, "measured_zero_excluded": zero}
    agree = int((np.sign(measured[keep]) == signs[keep]).sum())
    total = int(keep.sum())
    return {
        "agree": agree,
        "of": total,
        "share": round(agree / total, 4),
        "measured_zero_excluded": zero,
    }


def precision_recall_at_k(
    predicted: list[str], measured_rank: list[str], k_values=K_VALUES
) -> dict:
    """Overlap between the top-k predicted genes and the top-k measured movers."""
    out = {}
    for k in k_values:
        top_pred, top_meas = predicted[:k], set(measured_rank[:k])
        if not top_pred:
            out[str(k)] = None
            continue
        hits = sum(g in top_meas for g in top_pred)
        out[str(k)] = {
            "predicted_considered": len(top_pred),
            "hits": hits,
            "precision_at_k": round(hits / len(top_pred), 4),
            "recall_at_k": round(hits / min(k, len(measured_rank)), 4),
        }
    return out


def evaluate_signed_list(
    name: str,
    entries: list[tuple[str, str]],
    measured: dict,
    mapping: dict,
    rng: np.random.Generator,
) -> dict:
    """Score one signed gene list against the measured residual and change.

    ``entries`` is ``(signed_token, symbol)`` in generation order.
    """
    index = mapping["index"]
    eligible = [(t, g) for t, g in entries if g in index]
    missing = [g for _, g in entries if g not in index]
    if not eligible:
        return {"name": name, "entries": len(entries), "measurable": 0, "skipped": True}

    positions = np.array([index[g] for _, g in eligible])
    signs = np.array([1.0 if t.startswith("+") else -1.0 for t, _ in eligible])
    residual = measured["residual"][positions]
    change = measured["change_vs_control"][positions]
    shift = measured["mean_shift"][positions]

    # Ranking statistic, stated rather than implied: genes keep their within-direction
    # generation rank (0 = strongest), turned into a signed reciprocal rank. The output
    # alternates +/-, so overall position would conflate the two directions.
    rank_in_direction: dict[str, int] = {"+": 0, "-": 0}
    statistic = []
    for token, _ in eligible:
        sign = token[0]
        statistic.append((1.0 if sign == "+" else -1.0) / (1 + rank_in_direction[sign]))
        rank_in_direction[sign] += 1
    statistic = np.array(statistic)

    up = [g for t, g in eligible if t.startswith("+")]
    down = [g for t, g in eligible if t.startswith("-")]
    by_residual = sorted(index, key=lambda g: measured["residual"][index[g]])
    measured_up = list(reversed(by_residual))
    measured_down = by_residual

    # Random baselines: same size and direction composition, drawn from the measurable
    # universe with a fixed seed.
    universe = np.array(sorted(index))
    shares = []
    for _ in range(RANDOM_DRAWS):
        picked = rng.choice(len(universe), size=len(eligible), replace=False)
        rsigns = signs.copy()
        rng.shuffle(rsigns)
        rres = measured["residual"][np.array([index[g] for g in universe[picked]])]
        keep = rres != 0
        shares.append(float((np.sign(rres[keep]) == rsigns[keep]).mean()) if keep.any() else 0.0)
    shares = np.array(shares)

    return {
        "name": name,
        "entries": len(entries),
        "measurable": len(eligible),
        "coverage": round(len(eligible) / len(entries), 4),
        "not_measured": sorted(set(missing)),
        "n_up": len(up),
        "n_down": len(down),
        "token_vs_measured_residual": {
            "all": directional(signs, residual),
            "up_list": directional(signs[signs > 0], residual[signs > 0]),
            "down_list": directional(signs[signs < 0], residual[signs < 0]),
            "note": "The quantity a token describes: deviation from this dataset's own "
            "average perturbation response.",
        },
        "token_vs_measured_change_vs_control": {
            "all": directional(signs, change),
            "note": "Reported for completeness. A token is a residual, so agreement here "
            "is not the token's own claim.",
        },
        "rank_agreement": {
            "statistic": "signed reciprocal within-direction generation rank",
            "spearman_vs_measured_residual": spearman(statistic, residual),
            "spearman_vs_measured_change": spearman(statistic, change),
            "genes": len(eligible),
        },
        "precision_recall_at_k": {
            "up_vs_measured_most_increased": precision_recall_at_k(up, measured_up),
            "down_vs_measured_most_decreased": precision_recall_at_k(down, measured_down),
        },
        "random_baseline_same_size_and_composition": {
            "draws": RANDOM_DRAWS,
            "seed": SEED,
            "mean_share": round(float(shares.mean()), 4),
            "p05": round(float(np.quantile(shares, 0.05)), 4),
            "p95": round(float(np.quantile(shares, 0.95)), 4),
            "share_of_draws_at_or_above_prediction": round(
                float((shares >= (directional(signs, residual)["share"] or 0.0)).mean()),
                4,
            ),
        },
        "measured_summary": {
            "residual": {
                "mean_abs": round(float(np.abs(residual).mean()), 4),
                "zero": int((residual == 0).sum()),
            },
            "mean_shift_at_these_genes": {
                "mean_abs": round(float(np.abs(shift).mean()), 4),
            },
        },
    }


def decoder_free_directions(
    entries: list[tuple[str, str]], cellgemma_shift: dict[str, float]
) -> list[tuple[str, str, int]]:
    """(token, gene, implied direction vs control), with 0 where it is undetermined.

    ``predicted = baseline + residual`` and ``baseline = max(0, control + mean_shift)``,
    so when a token's sign and the gene's CellGemma mean shift agree, the prediction is
    on that side of the control; otherwise the tokens alone do not say.
    """
    out = []
    for token, gene in entries:
        token_sign = 1 if token.startswith("+") else -1
        shift = cellgemma_shift.get(gene)
        if shift is None or shift == 0:
            out.append((token, gene, 0))
            continue
        out.append((token, gene, token_sign if np.sign(shift) == token_sign else 0))
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--dataset", type=Path, required=True)
    p.add_argument("--out", type=Path, default=PHASE4 / "track_a_biological_consistency.json")
    args = p.parse_args(argv)
    if not args.dataset.is_file():
        raise SystemExit(f"dataset not found: {args.dataset}")

    from phase3_lib import build_prompt_assets, parse_signed_genes  # noqa: E402

    assets = build_prompt_assets()
    cellgemma_shift = {
        g: float(assets.baseline[i] - assets.control[i]) for i, g in enumerate(assets.genes)
    }

    reference_text = (
        ROOT / "benchmarks" / "gpu_reference" / "greedy" / "generated_text.txt"
    ).read_text(encoding="utf-8")
    reference = parse_signed_genes(reference_text, assets.gene_index)
    long_text = (ROOT / "benchmarks" / "phase3" / "long8192_mps" / "generated_text.txt").read_text(
        encoding="utf-8"
    )
    long_parsed = parse_signed_genes(long_text, assets.gene_index)

    def first_occurrence(order: list[str]) -> list[tuple[str, str]]:
        seen, out = set(), []
        for token in order:
            gene = token[1:]
            if gene in seen:
                continue
            seen.add(gene)
            out.append((token, gene))
        return out

    reference_entries = first_occurrence(reference.order)
    long_entries = first_occurrence(long_parsed.order)

    measured = load_measured(args.dataset)
    mapping = map_genes(measured, assets.genes)
    index = mapping["index"]
    rng = np.random.default_rng(SEED)

    results = {
        "schema": "perturbevidence.phase4-track-a/1",
        "status": (
            "TRAINING-FAMILY CONSISTENCY CHECK, NOT INDEPENDENT VALIDATION. This dataset "
            "family is named on the CellGemma model card as fine-tuning data; whether this "
            "MYC perturbation was held out for the released checkpoint is unknown."
        ),
        "dataset": dict(
            DATASET,
            local_sha256=sha256_file(args.dataset),
            local_md5=md5_file(args.dataset),
            md5_matches_figshare=md5_file(args.dataset) == DATASET["md5"],
            committed=False,
        ),
        "measured": {
            key: measured[key]
            for key in (
                "row",
                "myc_meta",
                "n_rows",
                "n_non_targeting_rows",
                "n_core_control_rows",
                "n_targeting_rows",
                "control_centring_max_abs",
            )
        },
        "data_preparation": {
            "value_meaning": DATASET["values"],
            "control_aggregation": (
                "Per-gene mean over the 97 core_control pseudobulk rows. These are "
                "perturbation-level pseudobulk rows, not individual cells; the file "
                "records no cell count for them."
            ),
            "non_targeting_rows_total": measured["n_non_targeting_rows"],
            "core_control_rows": measured["n_core_control_rows"],
            "perturbation_efficiency": {
                "fold_expr": round(measured["myc_meta"]["fold_expr"], 4),
                "reading": "MYC transcript at about 78% of control: a partial knockdown. "
                "The prompt states only 'knockdown', with no efficiency, so prediction and "
                "measurement are not matched on dose.",
            },
            "cells_behind_the_myc_row": measured["myc_meta"]["num_cells_filtered"],
            "replicates": (
                "One pseudobulk row per perturbation: no independent biological replicates "
                "of the MYC knockdown are present in this file."
            ),
            "expression_scale": (
                "z-units against batch controls, averaged over cells. Not an expression "
                "level, and not on CellGemma's log1p-normalized scale."
            ),
            "gene_mapping": {k: v for k, v in mapping.items() if k != "index"},
        },
        "quantities": {
            "change_vs_control": "MYC row minus the core-control mean",
            "mean_shift": "MEASURED: mean over the 2,176 targeting rows, control-centred: this "
            "dataset's own average perturbation response",
            "residual": "change_vs_control minus mean_shift: what a CellGemma token predicts",
        },
        "predictions": {},
        "baselines": {},
        "omitted_metrics": {
            "pearson_mae_rmse": (
                "Not computed between predictions and measurements. The measured values "
                "are z-units against this dataset's controls; CellGemma's decoded values "
                "are log1p-normalized expression from its own preprocessing. There is no "
                "verified transformation between the two, so a correlation of magnitudes, "
                "an MAE or an RMSE would not be measuring agreement."
            ),
            "signed_tokens_have_no_magnitude": (
                "Tokens carry direction and order only. No magnitude was invented for them."
            ),
        },
    }

    for name, entries in (
        ("production_reference_25", reference_entries),
        ("phase3_full_length_507", long_entries),
    ):
        results["predictions"][name] = evaluate_signed_list(name, entries, measured, mapping, rng)

    # Decoder-free implied direction against the untreated control.
    for name, entries in (
        ("production_reference_25", reference_entries),
        ("phase3_full_length_507", long_entries),
    ):
        implied = decoder_free_directions(entries, cellgemma_shift)
        determined = [(t, g, d) for t, g, d in implied if d != 0 and g in index]
        if determined:
            positions = np.array([index[g] for _, g, _ in determined])
            signs = np.array([float(d) for _, _, d in determined])
            change = measured["change_vs_control"][positions]
            results["predictions"][name]["decoder_free_direction_vs_control"] = {
                "determined_entries": len(determined),
                "undetermined_entries": sum(1 for _, _, d in implied if d == 0),
                "measurable_determined": len(determined),
                "agreement": directional(signs, change),
                "note": (
                    "Token sign plus CellGemma's own mean shift, compared with the "
                    "measured change against control. Undetermined entries are excluded, "
                    "not guessed."
                ),
            }

    # Baselines on the same eligible gene set as the full-length prediction.
    long_eligible = [(t, g) for t, g in long_entries if g in index]
    positions = np.array([index[g] for _, g in long_eligible])
    cg_shift = np.array([cellgemma_shift[g] for _, g in long_eligible])
    results["baselines"] = {
        "gene_set": "the 437 measurable genes of the full-length prediction",
        "no_change": {
            "definition": "predicts zero change for every gene",
            "directional_agreement": None,
            "why": "A constant zero prediction has no direction and no variation: "
            "directional agreement and correlation are undefined, not zero.",
        },
        "cellgemma_mean_shift": {
            "definition": "CellGemma's own clipped baseline-minus-control vector, "
            "max(0, control + mean_delta_global) - control, as a prediction of the "
            "direction against control. This is NOT this dataset's measured mean shift, "
            "and it is NOT the raw mean_delta_global: the floor at zero changes the value "
            "on most genes. See track_a_sensitivity.json.",
            "vs_measured_change_vs_control": directional(
                np.sign(cg_shift), measured["change_vs_control"][positions]
            ),
            "vs_measured_residual": directional(np.sign(cg_shift), measured["residual"][positions]),
            "spearman_vs_measured_change": spearman(
                cg_shift, measured["change_vs_control"][positions]
            ),
            "note": "The comparator the model card itself uses. Its agreement with the "
            "residual is measured, not predicted: a residual that averages to zero over "
            "perturbations for a gene does not imply balanced residual signs over genes "
            "for one perturbation, and this vector is not the mean shift that was "
            "subtracted. The measured residual signs here are 189 positive to 248 "
            "negative, so a constant all-negative prediction would score 0.5675.",
        },
        "measured_mean_shift_sanity_check": {
            "definition": "this dataset's own average perturbation response (mean over "
            "its 2,176 targeting rows) versus CellGemma's clipped baseline-minus-control "
            "vector, on the same genes: two different quantities, compared on rank only",
            "spearman": spearman(cg_shift, measured["mean_shift"][positions]),
            "note": "Tells us whether the two 'average response' baselines even describe "
            "the same thing. They are on different scales, so only rank is compared.",
        },
    }

    # The decisive comparison: the prediction is only worth something where it says
    # something the mean-shift baseline does not.
    baseline_signs = np.sign(cg_shift)
    token_signs = np.array([1.0 if t.startswith("+") else -1.0 for t, _ in long_eligible])
    res = measured["residual"][positions]
    chg = measured["change_vs_control"][positions]
    truth = np.sign(res)
    pred_right, base_right = token_signs == truth, baseline_signs == truth
    # A mean shift of exactly zero gives the baseline no direction: that is not a
    # disagreement, and it is counted apart so the figures below add up.
    baseline_undefined = baseline_signs == 0
    disagree = (token_signs != baseline_signs) & ~baseline_undefined
    results["baselines"]["prediction_versus_mean_shift_paired"] = {
        "gene_set": "the same 437 measurable genes, scored against the measured residual",
        "baseline_identity": "CellGemma's clipped baseline-minus-control vector, not this "
        "dataset's measured mean shift. The key names below say mean_shift for continuity "
        "with the first release of this file; read every one of them as that vector.",
        "prediction_correct": int(pred_right.sum()),
        "mean_shift_correct": int(base_right.sum()),
        "both_correct": int((pred_right & base_right).sum()),
        "both_wrong": int((~pred_right & ~base_right).sum()),
        "prediction_only_correct": int((pred_right & ~base_right).sum()),
        "mean_shift_only_correct": int((~pred_right & base_right).sum()),
        "entries_where_mean_shift_is_zero_no_baseline_direction": int(baseline_undefined.sum()),
        "entries_where_prediction_differs_from_mean_shift": int(disagree.sum()),
        "entries_where_prediction_repeats_mean_shift": int(
            ((token_signs == baseline_signs) & ~baseline_undefined).sum()
        ),
        "on_those_entries": {
            "prediction_correct": int(pred_right[disagree].sum()),
            "mean_shift_correct": int(base_right[disagree].sum()),
            "of": int(disagree.sum()),
            "exactly_one_must_be_correct": True,
            "prediction_share": round(float(pred_right[disagree].mean()), 4)
            if disagree.any()
            else None,
        },
        "reading": (
            "Where the token sign simply repeats CellGemma's own baseline-minus-control "
            "direction, agreement with the measured residual says nothing about the model "
            "beyond that vector. The entries where the two differ, and those where the "
            "vector has no direction, are the only places the prediction can add or lose "
            "accuracy; both shares are reported there, and the net gain is decomposed "
            "across the two in track_a_sensitivity.json."
        ),
    }
    results["baselines"]["prediction_versus_mean_shift_on_change_vs_control"] = {
        "prediction_token_sign_correct": directional(token_signs, chg),
        "mean_shift_correct": directional(baseline_signs, chg),
        "note": "Against the untreated control rather than the residual. The baseline here "
        "is CellGemma's clipped baseline-minus-control vector used as a direction "
        "prediction, which is the use the model card itself makes of it.",
    }

    results["statistical_note"] = (
        "Genes are not independent: co-expression and pathway structure correlate them, "
        "so a gene-level bootstrap would understate uncertainty and is not reported as a "
        "biological confidence interval. The random-list baselines hold size and "
        "direction composition fixed and are a reference distribution for the same "
        "measurement, not a significance test. Everything here is one perturbation in "
        "one cell line from one dataset."
    )

    PHASE4.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    # A flat per-gene table, so the headline numbers can be audited line by line.
    table = PHASE4 / "track_a_per_gene.csv"
    with table.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(
            [
                "prediction",
                "token",
                "gene",
                "ensembl",
                "generation_position",
                "measured_change_vs_control",
                "measured_mean_shift",
                "measured_residual",
                "token_agrees_residual",
                "token_agrees_change",
            ]  # fmt: skip
        )
        for name, entries in (
            ("production_reference_25", reference_entries),
            ("phase3_full_length_507", long_entries),
        ):
            for position, (token, gene) in enumerate(entries, start=1):
                if gene not in index:
                    continue
                i = index[gene]
                sign = 1 if token.startswith("+") else -1
                res = measured["residual"][i]
                chg = measured["change_vs_control"][i]
                w.writerow(
                    [
                        name,
                        token,
                        gene,
                        measured["ensembl"][i],
                        position,
                        repr(round(float(chg), 6)),
                        repr(round(float(measured["mean_shift"][i]), 6)),
                        repr(round(float(res), 6)),
                        bool(np.sign(res) == sign),
                        bool(np.sign(chg) == sign),
                    ]  # fmt: skip
                )

    for name, r in results["predictions"].items():
        d = r["token_vs_measured_residual"]["all"]
        rnd = r["random_baseline_same_size_and_composition"]
        print(
            f"{name}: {r['measurable']}/{r['entries']} measurable, "
            f"token vs residual {d['agree']}/{d['of']} ({d['share']}), "
            f"random {rnd['mean_share']} [{rnd['p05']}, {rnd['p95']}]"
        )
    print(f"wrote {args.out} and {table}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
