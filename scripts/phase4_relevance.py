"""Phase 4 Track B: provisional relevance labels, and the retrieval metrics.

    python scripts/phase4_relevance.py

Labels come from two parts, kept apart on purpose:

1. ``benchmarks/phase4/paper_facts.tsv`` — facts about each pooled paper, written by
   Claude reading the title and abstract: is MYC central, is MYC itself perturbed, which
   cells, which biology, is it a review. This is the judgment step, and it is
   **provisional**, not expert ground truth.
2. The per-question rules below — the rubric's decision order, written out as code, so
   the same facts give the same label every time and a reviewer can argue with the rule
   rather than with 484 separate opinions.

Neither step sees a ranking, an embedding score, or which system retrieved a paper.
A human reviewer overrides any label by filling in the annotation template; reviewed
labels are then reported separately and never averaged with these.

Metrics: Precision@5 and @12, pooled Recall@5 and @12, nDCG@5 and @12, the rank of the
first directly relevant paper, and coverage of direct and contextual evidence. Pooled
recall is recall over the judged pool only, **not exhaustive literature recall**: a paper
no system retrieved was never judged and cannot count against any of them.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASE4 = ROOT / "benchmarks" / "phase4"
GAIN = {"direct": 2, "contextual": 1, "irrelevant": 0}
CUTOFFS = (5, 12)


def load_facts() -> dict[str, set[str]]:
    facts = {}
    for line in (PHASE4 / "paper_facts.tsv").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#") or line.startswith("key\t"):
            continue
        key, tags = line.split("\t")
        facts[key] = set(tags.split())
    return facts


def label(qid: str, t: set[str]) -> str:
    """The rubric's decision order, per question. ``t`` is the paper's fact tags."""
    myc_any = {"myc", "myc_mention"} & t
    eryth_cells = {"k562", "eryth_line"} & t
    human = not ({"nonhuman"} & t)
    primary = not ({"review"} & t)

    if qid in {"Q01", "Q09"}:  # MYC loss and erythroid differentiation / globin in K562
        theme = "erythroid" in t or "globin" in t
        if "myc" in t and "myc_lof" in t and theme and eryth_cells:
            return "direct"
        if ("myc" in t and theme) or (theme and "k562" in t) or ("myc" in t and eryth_cells):
            return "contextual"
        if theme and human:
            return "contextual" if "review" in t or "erythroid" in t else "irrelevant"
        if "myc" in t and "myc_lof" in t:
            return "contextual"
        return "irrelevant"

    if qid == "Q02":  # MYC loss and ribosome biogenesis in human leukemia
        if "myc" in t and "ribo" in t and ("leuk" in t or eryth_cells) and primary:
            return "direct"
        if ("myc" in t and "ribo" in t) or (myc_any and "ribo" in t and "leuk" in t):
            return "contextual"
        if "ribo" in t and ("leuk" in t or myc_any) and human:
            return "contextual"
        return "irrelevant"

    if qid == "Q03":  # MYC and RNA polymerase III
        if "myc" in t and ({"pol3", "trna"} & t):
            return "direct"
        if ({"pol3", "trna", "pol1"} & t) or ("myc" in t and "ribo" in t):
            return "contextual"
        return "irrelevant"

    if qid == "Q04":  # GYPB induction on MYC depletion
        if "gypb" in t:
            return "direct" if "myc" in t else "contextual"
        if "myc" in t and "erythroid" in t:
            return "contextual"
        if "erythroid" in t and eryth_cells:
            return "contextual"
        return "irrelevant"

    if qid == "Q05":  # NOLC1 and WDR43 under MYC depletion
        if {"nolc1", "wdr43"} & t:
            return "direct" if "myc" in t else "contextual"
        if "myc" in t and ("nucleolus" in t or "ribo" in t):
            return "contextual"
        if "nucleolus" in t and human:
            return "contextual"
        return "irrelevant"

    if qid == "Q06":  # transcriptional changes from CRISPRi MYC knockdown in K562
        if "crispri_sc" in t and "k562" in t and primary:
            return "direct"
        if "crispri_sc" in t and ("myc" in t or "k562" in t):
            return "direct" if "myc" in t and "myc_lof" in t and primary else "contextual"
        if "crispri_sc" in t or ("myc" in t and "myc_lof" in t):
            return "contextual"
        return "irrelevant"

    if qid == "Q07":  # does MYC loss differ between K562 and other leukemia lines
        if "myc" in t and "myc_lof" in t and ("leuk" in t or eryth_cells):
            return "direct"
        if "myc" in t and ("leuk" in t or eryth_cells or "crispri_sc" in t):
            return "contextual"
        if myc_any and "leuk" in t:
            return "contextual"
        return "irrelevant"

    if qid == "Q08":  # is MYC required for the undifferentiated state of K562
        if "myc" in t and ("erythroid" in t or "globin" in t) and eryth_cells:
            return "direct"
        if "myc" in t and ("erythroid" in t or eryth_cells or "leuk" in t):
            return "contextual"
        if "erythroid" in t and "k562" in t:
            return "contextual"
        return "irrelevant"

    if qid == "Q10":  # nucleolar and rRNA processing genes as MYC targets
        if "myc" in t and ("nucleolus" in t or "ribo" in t):
            return "direct"
        if myc_any and ("nucleolus" in t or "ribo" in t):
            return "contextual"
        if ("nucleolus" in t or "ribo" in t) and human:
            return "contextual"
        return "irrelevant"

    if qid == "Q11":  # does MYC repress GATA1 or KLF1
        if "myc" in t and "gata_klf" in t:
            return "direct"
        if "gata_klf" in t or ("myc" in t and ("erythroid" in t or "globin" in t)):
            return "contextual"
        return "irrelevant"

    if qid == "Q12":  # what genome-scale Perturb-seq shows about MYC knockdown
        if "crispri_sc" in t and ("k562" in t or "myc" in t) and primary:
            return "direct"
        if "crispri_sc" in t:
            return "contextual"
        if "myc" in t and "myc_lof" in t:
            return "contextual"
        return "irrelevant"

    if qid == "Q13":  # SLC25A37 and MYC activity or erythroid maturation
        if "slc25a37" in t:
            return "direct" if ("erythroid" in t or "myc" in t) else "contextual"
        if "erythroid" in t and ("myc" in t or eryth_cells):
            return "contextual"
        return "irrelevant"

    if qid == "Q14":  # VIM change on MYC knockdown in K562
        if "vim" in t:
            return "direct" if ("myc" in t and eryth_cells) else "contextual"
        if "myc" in t and eryth_cells:
            return "contextual"
        return "irrelevant"

    raise KeyError(qid)


def dcg(gains: list[int]) -> float:
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg(ranked: list[str], labels: dict[str, str], k: int) -> float:
    gains = [GAIN[labels[key]] for key in ranked[:k]]
    ideal = sorted((GAIN[v] for v in labels.values()), reverse=True)[:k]
    best = dcg(ideal)
    return round(dcg(gains) / best, 4) if best else 0.0


def main() -> int:
    facts = load_facts()
    rankings = json.loads((PHASE4 / "rankings.json").read_text(encoding="utf-8"))
    questions = json.loads((PHASE4 / "questions.json").read_text(encoding="utf-8"))["questions"]
    splits = {q["id"]: q["split"] for q in questions}
    systems = ["europe_pmc_keyword", "bm25", "embeddinggemma_question", "perturbevidence_full"]

    labels: dict[str, dict[str, str]] = {}
    rows = ["question_id\tpaper_key\tprovisional_label\tfact_tags"]
    for qid, block in rankings["rankings"].items():
        labels[qid] = {}
        for key in block["pooled_for_annotation"]:
            tags = facts.get(key)
            if tags is None:
                raise SystemExit(f"{key} has no facts row; re-run after extending paper_facts.tsv")
            value = label(qid, tags)
            labels[qid][key] = value
            rows.append(f"{qid}\t{key}\t{value}\t{' '.join(sorted(tags))}")
    (PHASE4 / "relevance_provisional.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    template = ["question_id\tpaper_key\thuman_label\tuncertain\treason"]
    template += [f"{r.split(chr(9))[0]}\t{r.split(chr(9))[1]}\t\t\t" for r in rows[1:]]
    (PHASE4 / "relevance_template.tsv").write_text("\n".join(template) + "\n", encoding="utf-8")

    results: dict = {
        "schema": "perturbevidence.phase4-retrieval-metrics/1",
        "label_provenance": "provisional (Claude + documented rules); NOT expert ground truth",
        "pooled_recall_caveat": (
            "Recall is over the judged pool: the union of every system's top 12 on a "
            "frozen 424-paper candidate pool. It is not exhaustive literature recall."
        ),
        "gain": GAIN,
        "per_question": {},
        "by_system": {},
    }

    for qid, block in rankings["rankings"].items():
        label_map = labels[qid]
        totals = {
            "direct": sum(1 for v in label_map.values() if v == "direct"),
            "contextual": sum(1 for v in label_map.values() if v == "contextual"),
            "judged": len(label_map),
        }
        entry = {"split": splits[qid], "pool_labels": totals, "systems": {}}
        for system in systems:
            ranked = block[system]
            relevant = [k for k in ranked if label_map[k] != "irrelevant"]
            first_direct = next(
                (i + 1 for i, k in enumerate(ranked) if label_map[k] == "direct"), None
            )
            s = {
                "returned": len(ranked),
                "first_direct_rank": first_direct,
                "direct_at_12": sum(1 for k in ranked[:12] if label_map[k] == "direct"),
                "contextual_at_12": sum(1 for k in ranked[:12] if label_map[k] == "contextual"),
                "relevant_total": len(relevant),
            }
            for k in CUTOFFS:
                top = ranked[:k]
                hits = [key for key in top if label_map[key] != "irrelevant"]
                s[f"precision_at_{k}"] = round(len(hits) / k, 4)
                denominator = totals["direct"] + totals["contextual"]
                s[f"pooled_recall_at_{k}"] = (
                    round(len(hits) / denominator, 4) if denominator else None
                )
                s[f"ndcg_at_{k}"] = ndcg(ranked, label_map, k)
            entry["systems"][system] = s
        results["per_question"][qid] = entry

    for system in systems:
        for split in ("all", "development", "reserved"):
            ids = [q for q in results["per_question"] if split in ("all", splits[q])]
            got = [results["per_question"][q]["systems"][system] for q in ids]
            found = [g["first_direct_rank"] for g in got if g["first_direct_rank"]]
            results["by_system"].setdefault(system, {})[split] = {
                "questions": len(ids),
                "mean_precision_at_5": round(sum(g["precision_at_5"] for g in got) / len(got), 4),
                "mean_precision_at_12": round(sum(g["precision_at_12"] for g in got) / len(got), 4),
                "mean_pooled_recall_at_5": round(
                    sum(g["pooled_recall_at_5"] or 0 for g in got) / len(got), 4
                ),
                "mean_pooled_recall_at_12": round(
                    sum(g["pooled_recall_at_12"] or 0 for g in got) / len(got), 4
                ),
                "mean_ndcg_at_5": round(sum(g["ndcg_at_5"] for g in got) / len(got), 4),
                "mean_ndcg_at_12": round(sum(g["ndcg_at_12"] for g in got) / len(got), 4),
                "questions_with_a_direct_paper_in_top_12": len(found),
                "median_first_direct_rank": (sorted(found)[len(found) // 2] if found else None),
            }

    (PHASE4 / "retrieval_metrics.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )

    print(f"{len(rows) - 1} provisional judgments written")
    header = f"{'system':28s} {'P@5':>7s} {'P@12':>7s} {'R@12':>7s} {'nDCG@5':>7s} {'nDCG@12':>8s}"
    for split in ("all", "development", "reserved"):
        print(f"\n--- {split} ---\n{header}")
        for system in systems:
            b = results["by_system"][system][split]
            print(
                f"{system:28s} {b['mean_precision_at_5']:7.3f} "
                f"{b['mean_precision_at_12']:7.3f} {b['mean_pooled_recall_at_12']:7.3f} "
                f"{b['mean_ndcg_at_5']:7.3f} {b['mean_ndcg_at_12']:8.3f}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
