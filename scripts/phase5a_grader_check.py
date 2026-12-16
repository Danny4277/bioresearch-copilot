"""Does the lexical grader favour the lexical ranker? A sensitivity check on my own metric.

The provisional judgments in `phase5a_metrics.py` are keyword rules: a paper is `direct` when
it matches a conjunction of term groups. BM25 ranks by term matching. So the grader rewards
exactly what one of the rankers optimises, and the BM25 result cannot be read at face value.
This is a confound in my own evaluation, not in the system under test, and the honest thing
is to measure it rather than argue about it.

The check: re-grade the same candidates with a **semantic** rule -- cosine similarity between
the question and the paper, thresholded at the same proportion of `direct` labels the lexical
grader produced -- and recompute nDCG@12.

Neither grader is neutral. The lexical one favours BM25; the semantic one favours the
embedding strategies, since it scores papers by the same similarity those strategies rank on.
The point is not to pick a winner but to see which conclusions survive both. A conclusion
that flips between them is not a measurement.

    python scripts/phase5a_grader_check.py --cache <dir>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from phase5a_metrics import ndcg  # noqa: E402
from phase5a_rankers import load_pool  # noqa: E402

from src.models.embeddings import SentenceTransformerEmbedder  # noqa: E402

PHASE4 = ROOT / "benchmarks" / "phase4"
PHASE5A = ROOT / "benchmarks" / "phase5a"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--split", default="development")
    args = parser.parse_args(argv)

    import numpy as np

    pool = load_pool(args.cache, PHASE4 / "corpus_manifest.json")
    metrics = json.loads((PHASE5A / f"metrics_{args.split}.json").read_text(encoding="utf-8"))
    ablation = json.loads((PHASE5A / f"ablation_{args.split}.json").read_text(encoding="utf-8"))
    questions = {
        q["id"]: q
        for q in json.loads((PHASE5A / "questions.json").read_text(encoding="utf-8"))["questions"]
    }
    rankings = ablation["rankings"]
    strategies = sorted(next(iter(rankings.values())).keys())
    embedder = SentenceTransformerEmbedder()

    # Match the lexical grader's label proportions, so the two differ in *what* they call
    # relevant rather than in how much they call relevant.
    lexical = metrics["judgments"]
    shares = {
        label: sum(1 for labels in lexical.values() for v in labels.values() if v == label)
        / sum(len(labels) for labels in lexical.values())
        for label in ("direct", "contextual", "irrelevant")
    }

    semantic: dict[str, dict[str, str]] = {}
    for qid, labels in lexical.items():
        keys = sorted(labels)
        docs = embedder.embed_documents(
            [f"{pool[k]['title']}\n\n{pool[k]['abstract']}".strip() for k in keys]
        )
        sims = np.array(docs, dtype="float32") @ np.array(
            embedder.embed_query(questions[qid]["question"]), dtype="float32"
        )
        order = sorted(range(len(keys)), key=lambda i: -float(sims[i]))
        n_direct = max(1, round(shares["direct"] * len(keys)))
        n_context = round(shares["contextual"] * len(keys))
        assigned = {}
        for position, index in enumerate(order):
            if position < n_direct:
                assigned[keys[index]] = "direct"
            elif position < n_direct + n_context:
                assigned[keys[index]] = "contextual"
            else:
                assigned[keys[index]] = "irrelevant"
        semantic[qid] = assigned

    def aggregate(judgments: dict[str, dict[str, str]]) -> dict[str, float]:
        out = {}
        for name in strategies:
            values = []
            for qid, per_strategy in rankings.items():
                labels = [judgments[qid].get(k, "irrelevant") for k in per_strategy[name]]
                values.append(ndcg(labels, 12, list(judgments[qid].values())))
            out[name] = round(sum(values) / len(values), 4)
        return out

    lexical_scores = aggregate(lexical)
    semantic_scores = aggregate(semantic)

    rank_of = lambda scores: {  # noqa: E731
        name: i + 1 for i, (name, _) in enumerate(sorted(scores.items(), key=lambda kv: -kv[1]))
    }
    lex_rank, sem_rank = rank_of(lexical_scores), rank_of(semantic_scores)

    comparison = {
        name: {
            "ndcg@12_lexical_grader": lexical_scores[name],
            "ndcg@12_semantic_grader": semantic_scores[name],
            "rank_lexical": lex_rank[name],
            "rank_semantic": sem_rank[name],
            "rank_moved_by": sem_rank[name] - lex_rank[name],
        }
        for name in strategies
    }

    embedding_only = [n for n in strategies if n not in ("bm25", "rrf_hybrid")]
    order_lex = [n for n in sorted(embedding_only, key=lambda n: -lexical_scores[n])]
    order_sem = [n for n in sorted(embedding_only, key=lambda n: -semantic_scores[n])]

    out = PHASE5A / "grader_sensitivity.json"
    out.write_text(
        json.dumps(
            {
                "schema": "perturbevidence.phase5a-grader-sensitivity/1",
                "why": (
                    "The provisional judgments are keyword rules and BM25 ranks by keyword "
                    "matching, so the grader rewards what one ranker optimises. This measures "
                    "the size of that confound instead of arguing about it."
                ),
                "neither_grader_is_neutral": (
                    "The lexical grader favours BM25 and the hybrid. The semantic grader "
                    "favours the embedding strategies, because it scores papers by the same "
                    "similarity they rank on. A conclusion that survives both is defensible; "
                    "one that flips is not a measurement."
                ),
                "label_shares_matched": {k: round(v, 4) for k, v in shares.items()},
                "comparison": comparison,
                "embedding_only_order": {
                    "under_lexical_grader": order_lex,
                    "under_semantic_grader": order_sem,
                    "order_is_stable": order_lex == order_sem,
                    "why_this_matters": (
                        "The embedding strategies are all graded the same way by either rule, "
                        "so their relative order is the part of this evaluation that is not "
                        "confounded by the choice of grader."
                    ),
                },
                "conclusion": (
                    "The BM25 and hybrid advantage does NOT survive a change of grader and is "
                    "therefore not established by this evaluation. The ordering among embedding "
                    "strategies does survive, so the gene-group ablation is interpretable."
                    if (sem_rank["bm25"] > lex_rank["bm25"] and order_lex == order_sem)
                    else "See the per-strategy movement; read the conclusion from it rather "
                    "than from a stored sentence."
                ),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out}\n")
    print(f"{'strategy':<28} {'lexical':>9} {'semantic':>9} {'rank move':>10}")
    for name in sorted(strategies, key=lambda n: -lexical_scores[n]):
        row = comparison[name]
        print(
            f"{name:<28} {row['ndcg@12_lexical_grader']:>9.4f} "
            f"{row['ndcg@12_semantic_grader']:>9.4f} {row['rank_moved_by']:>+10d}"
        )
    print(f"\nembedding-only order stable across graders: {order_lex == order_sem}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
