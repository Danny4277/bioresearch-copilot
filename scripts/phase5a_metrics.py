"""Phase 5A: provisional relevance judgments and the metrics fixed in the protocol.

**Every judgment here is AI-generated and provisional.** It is applied by a rubric frozen
before any ranking was computed (`benchmarks/phase5a/rubric.md`), which keeps it honest about
ordering, but one model labelling its own retrieval is not independent validation. Blank
human sheets are produced alongside.

Judging is deliberately separated from ranking: `phase5a_ablation.py` produces rankings and
knows nothing about relevance, and this module grades a pool of candidates without knowing
which strategy proposed which paper.

    python scripts/phase5a_metrics.py --cache <dir> --split development
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from phase5a_rankers import load_pool  # noqa: E402

PHASE4 = ROOT / "benchmarks" / "phase4"
PHASE5A = ROOT / "benchmarks" / "phase5a"

GAIN = {"direct": 2.0, "contextual": 1.0, "irrelevant": 0.0}
DEPTHS = (5, 12, 20)

#: Per question: the terms that make a paper *directly* on topic, and the terms that make it
#: contextual. Written against the frozen rubric and committed with the judgments, so the
#: decision rule for each question is inspectable rather than implied.
RULES: dict[str, dict] = {
    "P01": {
        "direct_all": [
            ["myc"],
            ["rpl22", "ribosomal protein"],
            ["promoter", "chip", "bind", "occupanc"],
        ],
        "contextual_any": ["myc", "ribosom", "e-box", "transcription factor binding"],
    },
    "P02": {
        "direct_all": [
            ["tsr1", "40s", "pre-40s", "small subunit"],
            ["maturation", "biogenesis", "processing", "assembly"],
        ],
        "contextual_any": ["ribosom", "rrna", "nucleol"],
    },
    "P03": {
        "direct_all": [
            ["mrpl", "mitoribosom", "mitochondrial ribosom"],
            ["erythroid", "eryth", "k562", "haematopoi", "hematopoi"],
        ],
        "contextual_any": ["mitochondri", "ribosom", "erythroid"],
    },
    "P04": {
        "direct_all": [["dctpp1"], ["nucleotide", "dctp", "pyrophosphatase", "dntp"]],
        "contextual_any": ["dctpp1", "nucleotide metabolism", "dntp"],
    },
    "P05": {
        "direct_all": [["rrp1b"], ["nucleol", "rrna", "processing", "metasta"]],
        "contextual_any": ["rrp1b", "nucleol", "rrna processing"],
    },
    "P06": {
        "direct_all": [["e-box", "ebox", "caca", "motif"], ["myc"]],
        "contextual_any": ["myc", "promoter", "motif", "chip"],
    },
    "P07": {
        "direct_all": [
            ["crispri", "dcas9"],
            ["myc"],
            ["knockdown", "depletion", "efficiency", "time course", "kinetic"],
        ],
        "contextual_any": ["crispri", "myc knockdown", "dcas9"],
    },
    "P08": {
        "direct_all": [["degron", "dtag", "auxin", "protac", "degradation"], ["myc"]],
        "contextual_any": ["myc", "degron", "acute depletion"],
    },
    "P09": {
        "direct_all": [["amplif", "global", "transcriptional output", "universal"], ["myc"]],
        "contextual_any": ["myc", "transcriptional amplifier", "global transcription"],
    },
    "P10": {
        "direct_all": [["myc"], ["adapt", "recover", "rebound", "compensat", "resistan"]],
        "contextual_any": ["myc", "compensat", "adapt"],
    },
    "P11": {
        "direct_all": [["k562"], ["karyotype", "bcr-abl", "bcr/abl", "philadelphia", "chromosom"]],
        "contextual_any": ["k562", "bcr-abl", "chronic myeloid"],
    },
    "P12": {
        "direct_all": [["k562"], ["erythropoi", "erythroid differentiation", "model"]],
        "contextual_any": ["k562", "erythropoi", "erythroid"],
    },
    "P13": {
        "direct_all": [["imatinib", "sti571", "sti-571", "gleevec"], ["k562"]],
        "contextual_any": ["imatinib", "bcr-abl", "k562", "tyrosine kinase inhibitor"],
    },
    "P14": {
        "direct_all": [
            ["hemin", "haemin"],
            ["k562"],
            ["differentiat", "gata", "klf1", "nfe2", "transcription factor"],
        ],
        "contextual_any": ["erythroid differentiation", "gata1", "klf1", "nfe2", "hemin"],
    },
    "P15": {
        "direct_all": [["alas2"], ["erythroid", "maturation", "differentiat", "heme", "haem"]],
        "contextual_any": ["alas2", "heme biosynthesis", "erythroid"],
    },
    "P16": {
        "direct_all": [["globin"], ["switch"], ["k562", "erythroid"]],
        "contextual_any": ["globin", "hemoglobin", "haemoglobin", "k562"],
    },
    "P17": {
        "direct_all": [
            ["rrna"],
            ["kinetic", "time course", "temporal", "before", "precede", "rate"],
            ["myc"],
        ],
        "contextual_any": ["rrna", "ribosom", "myc", "nucleol"],
    },
    "P18": {
        "direct_all": [["p53", "tp53"], ["nucleol", "ribosom"], ["stress", "mdm2", "checkpoint"]],
        "contextual_any": ["p53", "nucleolar stress", "mdm2", "ribosom"],
    },
    "P19": {
        "direct_all": [["rrna", "pre-rrna"], ["processing", "cleavage", "its1", "its2"], ["myc"]],
        "contextual_any": ["rrna processing", "nucleol", "myc"],
    },
    "P20": {
        "direct_all": [
            ["myc"],
            ["erythroid", "globin", "differentiat"],
            ["decreas", "reduc", "impair", "block", "inhibit"],
        ],
        "contextual_any": ["myc", "erythroid differentiation", "globin"],
    },
    "P21": {
        "direct_all": [
            ["myc"],
            ["ribosom", "rrna", "nucleol"],
            ["growth", "cell size", "proliferat"],
        ],
        "contextual_any": ["myc", "ribosome biogenesis", "growth control"],
    },
    "P22": {
        "direct_all": [
            ["myc"],
            ["half-life", "half life", "stability", "turnover", "degradation rate"],
            ["k562"],
        ],
        "contextual_any": ["myc", "protein stability", "half-life", "k562"],
    },
}


def haystack(record: dict) -> str:
    return f"{record.get('title', '')} {record.get('abstract', '')}".lower()


def judge(qid: str, record: dict) -> str:
    """Grade one paper for one question by the frozen rule. Provisional, AI-generated."""
    rule = RULES[qid]
    text = haystack(record)
    if all(any(term in text for term in group) for group in rule["direct_all"]):
        return "direct"
    if any(term in text for term in rule["contextual_any"]):
        return "contextual"
    return "irrelevant"


def ndcg(labels: list[str], k: int, ideal: list[str]) -> float:
    def dcg(seq: list[str]) -> float:
        return sum(GAIN[label] / math.log2(i + 2) for i, label in enumerate(seq[:k]))

    best = dcg(sorted(ideal, key=lambda label: -GAIN[label]))
    return round(dcg(labels) / best, 4) if best else 0.0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--split", default="development")
    args = parser.parse_args(argv)

    pool = load_pool(args.cache, PHASE4 / "corpus_manifest.json")
    ablation = json.loads((PHASE5A / f"ablation_{args.split}.json").read_text(encoding="utf-8"))
    questions = {
        q["id"]: q
        for q in json.loads((PHASE5A / "questions.json").read_text(encoding="utf-8"))["questions"]
    }
    rankings = ablation["rankings"]
    strategies = sorted(next(iter(rankings.values())).keys())

    # Judge the union of every strategy's top 20: the judged pool. Papers outside it are
    # UNJUDGED, which is not the same as irrelevant, and is reported as such.
    judgments: dict[str, dict[str, str]] = {}
    for qid, per_strategy in rankings.items():
        candidates = sorted({key for ranked in per_strategy.values() for key in ranked[:20]})
        judgments[qid] = {key: judge(qid, pool[key]) for key in candidates}

    per_question: dict[str, dict] = {}
    for qid, per_strategy in rankings.items():
        labels_all = list(judgments[qid].values())
        directs = {k for k, v in judgments[qid].items() if v == "direct"}
        entry: dict[str, dict] = {}
        for name in strategies:
            ranked = per_strategy[name]
            labels = [judgments[qid].get(key, "irrelevant") for key in ranked]
            first_direct = next((i + 1 for i, key in enumerate(ranked) if key in directs), None)
            metrics = {
                "ndcg@12": ndcg(labels, 12, labels_all),
                "precision@5": round(sum(1 for x in labels[:5] if x != "irrelevant") / 5, 4),
                "precision@12": round(sum(1 for x in labels[:12] if x != "irrelevant") / 12, 4),
                "direct@5": sum(1 for x in labels[:5] if x == "direct"),
                "direct@12": sum(1 for x in labels[:12] if x == "direct"),
                "contextual@12": sum(1 for x in labels[:12] if x == "contextual"),
                "pooled_recall@12": (
                    round(len([k for k in ranked[:12] if k in directs]) / len(directs), 4)
                    if directs
                    else None
                ),
                "rank_of_first_direct": first_direct,
            }
            for depth in DEPTHS:
                metrics[f"ndcg@{depth}"] = ndcg(labels, depth, labels_all)
            entry[name] = metrics
        per_question[qid] = {
            "category": questions[qid]["category"],
            "judged_candidates": len(judgments[qid]),
            "direct_available": len(directs),
            "contextual_available": sum(1 for v in judgments[qid].values() if v == "contextual"),
            "coverage_limitation": (
                "no directly relevant paper exists in the judged pool for this question"
                if not directs
                else None
            ),
            "strategies": entry,
        }

    aggregate: dict[str, dict] = {}
    for name in strategies:
        rows = [per_question[q]["strategies"][name] for q in per_question]

        def mean(field: str, rows=rows) -> float:
            values = [r[field] for r in rows if r[field] is not None]
            return round(sum(values) / len(values), 4) if values else 0.0

        ranks = [r["rank_of_first_direct"] for r in rows if r["rank_of_first_direct"]]
        aggregate[name] = {
            "ndcg@12": mean("ndcg@12"),
            "ndcg@5": mean("ndcg@5"),
            "ndcg@20": mean("ndcg@20"),
            "precision@5": mean("precision@5"),
            "precision@12": mean("precision@12"),
            "pooled_recall@12": mean("pooled_recall@12"),
            "direct@5_total": sum(r["direct@5"] for r in rows),
            "direct@12_total": sum(r["direct@12"] for r in rows),
            "contextual@12_total": sum(r["contextual@12"] for r in rows),
            "questions_with_a_direct_in_top12": sum(1 for r in rows if r["direct@12"] > 0),
            "mean_rank_of_first_direct": (round(sum(ranks) / len(ranks), 2) if ranks else None),
        }

    out = PHASE5A / f"metrics_{args.split}.json"
    out.write_text(
        json.dumps(
            {
                "schema": "perturbevidence.phase5a-metrics/1",
                "split": args.split,
                "judgments_are": (
                    "AI-generated and PROVISIONAL, applied by the rubric frozen in rubric.md "
                    "before any ranking was computed. One model labelling its own retrieval is "
                    "not independent scientific validation. Human sheets are prepared but no "
                    "human has annotated."
                ),
                "judged_pool": (
                    "The union of every strategy's top 20 per question. Papers outside it are "
                    "UNJUDGED, which is reported separately and is not the same as irrelevant."
                ),
                "pooled_recall_means": (
                    "Recall against the directly relevant papers in the judged pool only. It is "
                    "NOT recall against the literature, and not against the 424-paper corpus."
                ),
                "no_significance_claimed": (
                    f"{len(per_question)} questions. Differences are reported with per-question "
                    "detail; no statistical test was run and none is claimed."
                ),
                "judgment_counts": {
                    qid: {
                        label: sum(1 for v in labels.values() if v == label)
                        for label in ("direct", "contextual", "irrelevant")
                    }
                    for qid, labels in judgments.items()
                },
                "aggregate": aggregate,
                "per_question": per_question,
                "judgments": judgments,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out}\n")
    print(f"{'strategy':<28} {'nDCG@12':>8} {'P@5':>7} {'P@12':>7} {'direct@12':>10}")
    for name, row in sorted(aggregate.items(), key=lambda kv: -kv[1]["ndcg@12"]):
        print(
            f"{name:<28} {row['ndcg@12']:>8.4f} {row['precision@5']:>7.4f} "
            f"{row['precision@12']:>7.4f} {row['direct@12_total']:>10}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
