"""Phase 5B relevance grading and metrics. Offline; no API.

The judgments are **AI-generated proxies**, pre-registered as keyword rules written from the
question text alone, before any ranking was examined. `phase5b_grader_check.py` re-grades
semantically as a sensitivity check, because in Phase 5A the two graders disagreed enough to
move BM25 three ranks.

These are development instruments. They are not independent human validation.

    python scripts/phase5b_metrics.py --cache <dir> --split development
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

PHASE5B = ROOT / "benchmarks" / "phase5b"
PHASE4 = ROOT / "benchmarks" / "phase4"
GAIN = {"direct": 2.0, "contextual": 1.0, "irrelevant": 0.0}

#: Per-question rules, written from the question text before any ranking was examined.
#: ``direct_all``: every term group must match (a group matches if any of its terms appears).
#: ``contextual_any``: any one term marks topical relevance.
RULES: dict[str, dict] = {
    "B01": {
        "direct_all": [["myc"], ["max"], ["dimer", "heterodimer", "bhlh", "leucine zipper"]],
        "contextual_any": ["myc", "max", "e-box", "transcription factor", "dna binding"],
    },
    "B02": {
        "direct_all": [["myc"], ["pause", "p-tefb", "cdk9", "elongation"]],
        "contextual_any": ["myc", "rna polymerase ii", "elongation", "transcription", "promoter"],
    },
    "B03": {
        "direct_all": [["myc"], ["autoregulat", "negative feedback", "its own promoter"]],
        "contextual_any": ["myc", "feedback", "promoter", "transcription", "regulation"],
    },
    "B04": {
        "direct_all": [["bet ", "bromodomain", "jq1", "brd4", "i-bet"], ["myc"]],
        "contextual_any": ["bromodomain", "myc", "leukemia", "inhibitor", "super-enhancer"],
    },
    "B05": {
        "direct_all": [["myc"], ["g1", "s phase", "cell cycle", "cyclin", "cdk"]],
        "contextual_any": ["cell cycle", "myc", "proliferation", "cyclin", "arrest"],
    },
    "B06": {
        "direct_all": [["gata1", "gata-1"], ["globin", "hbb", "hbg", "locus control"]],
        "contextual_any": ["gata1", "globin", "erythroid", "transcription factor", "occupancy"],
    },
    "B07": {
        "direct_all": [["myc"], ["apopto", "cell death", "caspase"]],
        "contextual_any": ["apopto", "myc", "leukemia", "differentiation", "cell death"],
    },
    "B08": {
        "direct_all": [
            ["myc"],
            ["ribosom"],
            ["unchanged", "no change", "not altered", "independent"],
        ],
        "contextual_any": ["ribosom", "myc", "rrna", "nucleol", "biogenesis"],
    },
    "B09": {
        "direct_all": [
            ["k562"],
            ["growth arrest", "proliferat", "cell cycle"],
            ["erythroid", "differentiation"],
        ],
        "contextual_any": ["k562", "erythroid", "differentiation", "growth", "proliferat"],
    },
    "B10": {
        "direct_all": [
            ["mycn", "mycl", "n-myc", "l-myc", "paralog"],
            ["compensat", "redundan", "substitut"],
        ],
        "contextual_any": ["mycn", "mycl", "paralog", "myc family", "redundan"],
    },
    "B11": {
        "direct_all": [
            ["resistan", "selection", "outgrowth", "escape"],
            ["knockdown", "suppression", "shrna", "crispri"],
        ],
        "contextual_any": ["resistan", "selection", "knockdown", "clone", "adaptation"],
    },
    "B12": {
        "direct_all": [
            ["myc"],
            ["hematopoietic stem", "haematopoietic stem", "hsc"],
            ["self-renewal", "renewal", "quiescen"],
        ],
        "contextual_any": ["hematopoietic", "haematopoietic", "stem cell", "myc", "self-renewal"],
    },
    "B13": {
        "direct_all": [
            ["heme", "haem"],
            ["biosynthesis", "synthesis", "pathway"],
            ["erythroid", "maturation"],
        ],
        "contextual_any": ["heme", "haem", "alas2", "erythroid", "porphyrin", "biosynthesis"],
    },
    "B14": {
        "direct_all": [
            ["iron"],
            ["erythroid"],
            ["membrane", "glycophorin", "transferrin", "band 3"],
        ],
        "contextual_any": ["iron", "erythroid", "transferrin", "membrane", "glycophorin"],
    },
    "B15": {
        "direct_all": [
            ["crispr interference", "crispri"],
            ["rna interference", "rnai", "shrna", "sirna"],
            ["off-target", "specificity"],
        ],
        "contextual_any": ["crispri", "rnai", "shrna", "off-target", "knockdown", "specificity"],
    },
    "B16": {
        "direct_all": [
            ["single-cell", "single cell", "scrna"],
            ["bulk"],
            ["heterogen", "differentiation"],
        ],
        "contextual_any": ["single-cell", "bulk", "heterogen", "transcriptom", "rna-seq"],
    },
    "B17": {
        "direct_all": [["npm1", "nucleophosmin"], ["nucleolar stress", "nucleolus", "nucleolar"]],
        "contextual_any": ["npm1", "nucleophosmin", "nucleol", "stress", "marker"],
    },
    "B18": {
        "direct_all": [["erythroid"], ["progenitor"], ["proliferat", "differentiat"]],
        "contextual_any": [
            "erythroid",
            "progenitor",
            "differentiation",
            "proliferat",
            "transcriptional",
        ],
    },
    # The four insufficient-evidence questions. Direct evidence should be rare or absent by
    # construction; a low score here is the correct outcome, not a retrieval failure.
    "B19": {
        "direct_all": [
            ["copy number", "absolute quantif", "molecules per cell"],
            ["myc"],
            ["k562"],
        ],
        "contextual_any": ["myc", "k562", "crispri", "quantif", "mrna"],
    },
    "B20": {
        "direct_all": [["single nucleotide"], ["guide", "sgrna"], ["myc promoter"]],
        "contextual_any": ["guide", "sgrna", "promoter", "myc", "crispri"],
    },
    "B21": {
        "direct_all": [["complete set", "exhaustive", "all myc-dependent"], ["k562"]],
        "contextual_any": ["myc", "k562", "target gene", "genome-wide", "perturb"],
    },
    "B22": {
        "direct_all": [
            ["fraction", "percentage", "proportion"],
            ["twofold", "2-fold", "two-fold"],
            ["myc"],
        ],
        "contextual_any": ["myc", "knockdown", "transcriptom", "differential", "fold change"],
    },
    "B23": {
        "direct_all": [
            ["ahsp", "alpha-hemoglobin stabilizing", "erythroid associated factor"],
            ["gata1", "gata-1", "erythroid"],
        ],
        "contextual_any": ["ahsp", "gata1", "erythroid", "hemoglobin", "chaperone"],
    },
    "B24": {
        "direct_all": [
            ["hbz", "zeta-globin", "zeta globin"],
            ["embryonic", "fetal", "developmental"],
        ],
        "contextual_any": ["hbz", "zeta", "globin", "embryonic", "fetal", "switching"],
    },
}


def judge(qid: str, record: dict) -> str:
    """Grade one paper for one question. Topical relevance and experimental directness are
    kept apart: ``contextual`` means on topic without being evidence for this claim."""
    rule = RULES[qid]
    text = f"{record['title']} {record['abstract']}".lower()
    if all(any(term in text for term in group) for group in rule["direct_all"]):
        return "direct"
    if any(term in text for term in rule["contextual_any"]):
        return "contextual"
    return "irrelevant"


def ndcg(labels: list[str], k: int, ideal: list[str]) -> float:
    def dcg(seq: list[str]) -> float:
        return sum(GAIN[lab] / math.log2(i + 2) for i, lab in enumerate(seq[:k]))

    best = dcg(sorted(ideal, key=lambda lab: -GAIN[lab]))
    return round(dcg(labels) / best, 4) if best else 0.0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--split", default="development", choices=["development", "reserved"])
    args = parser.parse_args(argv)

    experiments = json.loads(
        (PHASE5B / f"experiments_{args.split}.json").read_text(encoding="utf-8")
    )
    pool = load_pool(args.cache, PHASE4 / "corpus_manifest.json")
    questions = {
        q["id"]: q
        for q in json.loads((PHASE5B / "questions.json").read_text(encoding="utf-8"))["questions"]
    }

    results: dict = {
        "schema": "perturbevidence.phase5b-metrics/1",
        "split": args.split,
        "judgments_are": (
            "AI-generated keyword proxies, pre-registered from the question text before any "
            "ranking was examined. NOT independent human validation."
        ),
        "experiment_a": {},
        "experiment_b": {},
        "judgment_coverage": {},
    }

    for section, key in (
        ("experiment_a", "experiment_a_candidate_pool"),
        ("experiment_b", "experiment_b_equal_pool"),
    ):
        per_question: dict = {}
        configs = sorted({c for q in experiments[key].values() for c in q})
        judged_total = 0
        for qid, by_config in experiments[key].items():
            # The judged pool is the union of every configuration's results for this
            # question. Anything outside it is UNJUDGED, which is not irrelevant.
            judged_keys = sorted({k for cfg in by_config.values() for k in cfg["ranking"]})
            labels = {k: judge(qid, pool[k]) for k in judged_keys}
            judged_total += len(judged_keys)
            ideal = list(labels.values())
            row: dict = {}
            for cfg, rec in by_config.items():
                seq = [labels[k] for k in rec["ranking"]]
                row[cfg] = {
                    "ndcg@5": ndcg(seq, 5, ideal),
                    "ndcg@12": ndcg(seq, 12, ideal),
                    "precision@5": round(sum(1 for lab in seq[:5] if lab != "irrelevant") / 5, 4),
                    "precision@12": round(
                        sum(1 for lab in seq[:12] if lab != "irrelevant") / 12, 4
                    ),
                    "direct@12": sum(1 for lab in seq[:12] if lab == "direct"),
                    "contextual@12": sum(1 for lab in seq[:12] if lab == "contextual"),
                    "pooled_recall@12": round(
                        sum(1 for lab in seq[:12] if lab == "direct")
                        / max(1, sum(1 for lab in labels.values() if lab == "direct")),
                        4,
                    )
                    if any(lab == "direct" for lab in labels.values())
                    else None,
                    "first_direct_rank": next(
                        (i + 1 for i, lab in enumerate(seq) if lab == "direct"), None
                    ),
                    "returned": len(rec["ranking"]),
                    "seconds": rec["seconds"],
                }
            row["_judged"] = {
                "judged_papers": len(judged_keys),
                "direct_available": sum(1 for lab in labels.values() if lab == "direct"),
                "contextual_available": sum(1 for lab in labels.values() if lab == "contextual"),
                "unjudged_in_corpus": len(pool) - len(judged_keys),
                "expected_evidence_type": questions[qid]["evidence_type"],
            }
            per_question[qid] = row
        results[section] = {"per_question": per_question}
        results["judgment_coverage"][section] = {
            "judged_question_paper_pairs": judged_total,
            "corpus_size": len(pool),
            "note": (
                "Unjudged papers are reported separately and are NOT counted as irrelevant. "
                "Pooled recall is recall against the judged pool, never exhaustive corpus "
                "recall."
            ),
        }

        # Aggregates.
        aggregate: dict = {}
        for cfg in configs:
            rows = [per_question[q][cfg] for q in per_question]
            aggregate[cfg] = {
                "ndcg@5": round(sum(r["ndcg@5"] for r in rows) / len(rows), 4),
                "ndcg@12": round(sum(r["ndcg@12"] for r in rows) / len(rows), 4),
                "precision@5": round(sum(r["precision@5"] for r in rows) / len(rows), 4),
                "precision@12": round(sum(r["precision@12"] for r in rows) / len(rows), 4),
                "direct@12_total": sum(r["direct@12"] for r in rows),
                "contextual@12_total": sum(r["contextual@12"] for r in rows),
                "mean_seconds": round(sum(r["seconds"] for r in rows) / len(rows), 4),
                "questions_with_no_direct_evidence_found": sum(
                    1 for r in rows if r["first_direct_rank"] is None
                ),
            }
        results[section]["aggregate"] = aggregate

    path = PHASE5B / f"metrics_{args.split}.json"
    path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path}\n")
    for section in ("experiment_a", "experiment_b"):
        print(f"=== {section} ({args.split}) ===")
        agg = results[section]["aggregate"]
        print(f"{'config':<20}{'nDCG@5':>8}{'nDCG@12':>9}{'P@5':>7}{'P@12':>7}{'direct@12':>11}")
        for cfg in sorted(agg, key=lambda c: -agg[c]["ndcg@12"]):
            a = agg[cfg]
            print(
                f"{cfg:<20}{a['ndcg@5']:>8}{a['ndcg@12']:>9}{a['precision@5']:>7}"
                f"{a['precision@12']:>7}{a['direct@12_total']:>11}"
            )
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
