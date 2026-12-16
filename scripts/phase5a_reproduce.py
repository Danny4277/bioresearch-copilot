"""Check that `released_full` really is the released strategy, and that Phase 4 reproduces.

Two independent checks, because a baseline you cannot reproduce is not a baseline:

1. **Production agreement.** For each question, rank with `released_full` from this module's
   own reconstruction, and separately with production's `build_retrieval_plan` plus
   `retrieve_evidence`. The top-12 keys and their order must be identical.
2. **Phase 4 agreement.** Re-run `released_full` on the Phase 4 questions and compare against
   the rankings Phase 4 recorded. Those questions are spent for selection, but reproducing
   their numbers is exactly what they are still good for.

    python scripts/phase5a_reproduce.py --cache <dir>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from phase5a_ablation import GENES_PER_GROUP, strategy_texts  # noqa: E402
from phase5a_rankers import embedding_rank, load_pool  # noqa: E402

from src.models.embeddings import SentenceTransformerEmbedder  # noqa: E402
from src.pipelines import research_pipeline  # noqa: E402
from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction  # noqa: E402
from src.retrieval.europe_pmc import Paper  # noqa: E402
from src.retrieval.vector_store import VectorStore  # noqa: E402

PHASE4 = ROOT / "benchmarks" / "phase4"
PHASE5A = ROOT / "benchmarks" / "phase5a"


def as_paper(record: dict) -> Paper:
    source, identifier = record["key"].split(":", 1)
    return Paper(
        id=identifier,
        source=source,
        title=record["title"],
        abstract=record["abstract"],
        authors=record.get("authors", ""),
        journal=record.get("journal", ""),
        year=record.get("year"),
        pmid=record.get("pmid"),
        doi=record.get("doi"),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args(argv)

    pool = load_pool(args.cache, PHASE4 / "corpus_manifest.json")
    predictions, provenance = load_prediction()
    up = [g.symbol for g in predictions.up[:GENES_PER_GROUP]]
    down = [g.symbol for g in predictions.down[:GENES_PER_GROUP]]
    embedder = SentenceTransformerEmbedder()
    config = research_pipeline.PipelineConfig(fetch=False)

    # Production's own index, built the way the app builds it.
    store = VectorStore(model_id=embedder.model_id, dim=embedder.dim)
    store.add_papers([as_paper(pool[k]) for k in sorted(pool)], embedder)

    # This module's reconstruction, from one shared embedding pass.
    keys = sorted(pool)
    # Exactly production's paper_text(): title, blank line, abstract.
    vectors = embedder.embed_documents(
        [f"{pool[k]['title']}\n\n{pool[k]['abstract']}".strip() for k in keys]
    )
    pool_vectors = dict(zip(keys, vectors, strict=True))

    results: dict[str, dict] = {}

    # ---- check 1: agreement with production, on the new questions
    new_questions = json.loads((PHASE5A / "questions.json").read_text(encoding="utf-8"))
    agreement = {}
    for question in new_questions["questions"]:
        text = question["question"]
        plan = research_pipeline.build_retrieval_plan(
            text, predictions, MYC_K562_CONTEXT, config.genes_per_group
        )
        produced = research_pipeline.retrieve_evidence(
            plan,
            store,
            embedder,
            fetch=False,
            max_results_per_query=config.max_results_per_query,
            k=config.k,
        )
        production_keys = [item.key for item in produced.evidence]
        texts, diversity = strategy_texts("released_full", text, up, down)
        reconstructed = embedding_rank(texts, pool_vectors, embedder, config.k, diversity=diversity)
        agreement[question["id"]] = {
            "identical": production_keys == reconstructed,
            "production": production_keys,
            "reconstructed": reconstructed,
        }
        matched = agreement[question["id"]]["identical"]
        print(f"  {question['id']}: {'match' if matched else 'DIFFERS'}")
    results["production_agreement"] = {
        "questions": len(agreement),
        "all_identical": all(a["identical"] for a in agreement.values()),
        "mismatched": [qid for qid, a in agreement.items() if not a["identical"]],
        "per_question": {qid: a["identical"] for qid, a in agreement.items()},
        "what_this_shows": (
            "That phase5a_rankers reconstructs the released strategy exactly, so the "
            "ablations differ from the baseline only in the component each removes."
        ),
    }

    # ---- check 2: the Phase 4 rankings reproduce
    phase4_questions = json.loads((PHASE4 / "questions.json").read_text(encoding="utf-8"))
    phase4_rankings = json.loads((PHASE4 / "rankings.json").read_text(encoding="utf-8"))["rankings"]
    reproduced = {}
    for question in phase4_questions["questions"]:
        qid, text = question["id"], question["question"]
        texts, diversity = strategy_texts("released_full", text, up, down)
        mine = embedding_rank(texts, pool_vectors, embedder, config.k, diversity=diversity)
        recorded = phase4_rankings[qid]["perturbevidence_full"]
        reproduced[qid] = mine == recorded
        print(f"  phase4 {qid}: {'reproduced' if reproduced[qid] else 'DIFFERS'}")
    results["phase4_reproduction"] = {
        "questions": len(reproduced),
        "all_reproduced": all(reproduced.values()),
        "differing": [qid for qid, ok in reproduced.items() if not ok],
        "per_question": reproduced,
        "note": (
            "The Phase 4 questions are spent for selection. Reproducing their recorded "
            "rankings is the one use they still have."
        ),
    }

    results["schema"] = "perturbevidence.phase5a-reproduction/1"
    results["embedder"] = embedder.model_id
    out = PHASE5A / "baseline_reproduction.json"
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"\nwrote {out}")
    ok = results["production_agreement"]["all_identical"]
    print(f"production agreement: {ok}")
    print(f"phase 4 reproduction: {results['phase4_reproduction']['all_reproduced']}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
