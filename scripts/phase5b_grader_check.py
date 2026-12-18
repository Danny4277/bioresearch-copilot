"""Phase 5B grader sensitivity: re-grade semantically and see which conclusions survive.

The pre-registered judge in ``phase5b_metrics.py`` is a keyword rule, and BM25 ranks by
keyword matching. That confound is not an argument to be settled by assertion, so this
re-grades the same pools with an embedding-similarity rule at **matched label proportions**
-- the same number of direct and contextual labels per question, assigned by semantic
similarity to the question instead of by term matching. A conclusion that survives both
graders does not depend on resolving the confound; one that does not survive is not claimed.

    python scripts/phase5b_grader_check.py --cache <dir> --split development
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

from phase5a_rankers import load_pool  # noqa: E402
from phase5b_metrics import judge, ndcg  # noqa: E402

from src.models.embeddings import SentenceTransformerEmbedder  # noqa: E402

PHASE5B = ROOT / "benchmarks" / "phase5b"
PHASE4 = ROOT / "benchmarks" / "phase4"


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
    embedder = SentenceTransformerEmbedder()

    comparison: dict = {}
    for section in ("experiment_a_candidate_pool", "experiment_b_equal_pool"):
        per_config_lex: dict[str, list[float]] = {}
        per_config_sem: dict[str, list[float]] = {}
        for qid, by_config in experiments[section].items():
            judged = sorted({k for cfg in by_config.values() for k in cfg["ranking"]})
            lexical = {k: judge(qid, pool[k]) for k in judged}

            # Matched proportions: the semantic grader hands out exactly as many direct and
            # contextual labels as the lexical one, so the two differ in WHICH papers they
            # pick, not in how generous they are.
            n_direct = sum(1 for v in lexical.values() if v == "direct")
            n_context = sum(1 for v in lexical.values() if v == "contextual")
            query = np.asarray(embedder.embed_query(questions[qid]["question"]), dtype=np.float32)
            docs = np.asarray(
                embedder.embed_documents(
                    [f"{pool[k]['title']}\n\n{pool[k]['abstract']}".strip() for k in judged]
                ),
                dtype=np.float32,
            )
            sims = docs @ query
            order = sorted(range(len(judged)), key=lambda i: -float(sims[i]))
            semantic = dict.fromkeys(judged, "irrelevant")
            for rank, i in enumerate(order):
                if rank < n_direct:
                    semantic[judged[i]] = "direct"
                elif rank < n_direct + n_context:
                    semantic[judged[i]] = "contextual"

            for cfg, rec in by_config.items():
                for labels, store in ((lexical, per_config_lex), (semantic, per_config_sem)):
                    seq = [labels[k] for k in rec["ranking"]]
                    store.setdefault(cfg, []).append(ndcg(seq, 12, list(labels.values())))

        lex = {c: round(sum(v) / len(v), 4) for c, v in per_config_lex.items()}
        sem = {c: round(sum(v) / len(v), 4) for c, v in per_config_sem.items()}
        lex_rank = {c: i + 1 for i, c in enumerate(sorted(lex, key=lambda c: -lex[c]))}
        sem_rank = {c: i + 1 for i, c in enumerate(sorted(sem, key=lambda c: -sem[c]))}
        comparison[section] = {
            c: {
                "lexical_ndcg@12": lex[c],
                "semantic_ndcg@12": sem[c],
                "lexical_rank": lex_rank[c],
                "semantic_rank": sem_rank[c],
                "rank_movement": sem_rank[c] - lex_rank[c],
            }
            for c in lex
        }

    out = {
        "schema": "perturbevidence.phase5b-grader-sensitivity/1",
        "split": args.split,
        "method": (
            "The same pools re-graded by embedding similarity to the question, at matched "
            "label proportions per question. The graders differ in which papers they call "
            "relevant, not in how many."
        ),
        "why": (
            "The pre-registered grader is lexical and BM25 is lexical. Any BM25 advantage "
            "measured by a keyword rule is suspect until it is shown to survive a grader "
            "that does not share its bias."
        ),
        "comparison": comparison,
    }
    path = PHASE5B / f"grader_sensitivity_{args.split}.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path}\n")
    for section, rows in comparison.items():
        print(f"=== {section} ===")
        print(f"{'config':<20}{'lexical':>9}{'semantic':>10}{'movement':>10}")
        for c in sorted(rows, key=lambda c: -rows[c]["lexical_ndcg@12"]):
            r = rows[c]
            move = f"{r['rank_movement']:+d}" if r["rank_movement"] else "0"
            print(f"{c:<20}{r['lexical_ndcg@12']:>9}{r['semantic_ndcg@12']:>10}{move:>10}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
