"""Phase 5A: baseline reproduction and the component-by-component ablations.

Runs the eight strategies fixed in `benchmarks/phase5a/protocol.md` over the frozen Phase 4
corpus, on the **development** questions only. The reserved split is handled by
`phase5a_reserved.py`, which runs once after the candidate is locked.

    python scripts/phase5a_ablation.py --cache <dir> [--split development]

Writes `benchmarks/phase5a/ablation_<split>.json`. No network, no API, no Gemini.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from phase5a_rankers import (  # noqa: E402
    BM25,
    Timer,
    embedding_rank,
    load_pool,
    released_ranking_texts,
    rrf_fuse,
    sha256_text,
)

from src.models.embeddings import SentenceTransformerEmbedder  # noqa: E402
from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction  # noqa: E402
from src.pipelines.schemas import RankingText  # noqa: E402

PHASE4 = ROOT / "benchmarks" / "phase4"
PHASE5A = ROOT / "benchmarks" / "phase5a"
GENES_PER_GROUP = 8
DEPTHS = (5, 12, 20)


def strategy_texts(name: str, question: str, up: list[str], down: list[str]):
    """The ranking texts and diversity setting for one candidate strategy."""
    target, cell = MYC_K562_CONTEXT.perturbation_target, MYC_K562_CONTEXT.cell_line
    released = released_ranking_texts(question, target, cell, up, down)
    question_text = RankingText(label="question", purpose="question", text=question)
    context_text = next(t for t in released if t.label == "context")
    gene_texts = [t for t in released if t.label.startswith(("neutral:", "contrary:"))]

    if name == "released_full":
        return released, len(released)
    if name == "question_only":
        return [question_text], 0
    if name == "context_no_genes":
        # (A) remove gene-group expansion, keep biological context
        return [question_text, context_text], 0
    if name == "expansion_no_diversity":
        # (B) all released texts, diversity rule off
        return released, 0
    if name == "question_limited_diversity":
        # (B) minimal diversity over question + context
        return [question_text, context_text], 1
    if name == "no_context":
        # (C) question + gene texts, context text removed
        return [question_text, *gene_texts], 0
    raise ValueError(name)


EMBEDDING_STRATEGIES = (
    "released_full",
    "question_only",
    "context_no_genes",
    "expansion_no_diversity",
    "question_limited_diversity",
    "no_context",
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--split", default="development")
    parser.add_argument("--questions", type=Path, default=PHASE5A / "questions.json")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    manifest_path = PHASE4 / "corpus_manifest.json"
    pool = load_pool(args.cache, manifest_path)
    questions = [
        q
        for q in json.loads(args.questions.read_text(encoding="utf-8"))["questions"]
        if q["split"] == args.split
    ]
    print(f"{len(pool)} papers, {len(questions)} {args.split} questions")

    predictions, _ = load_prediction()
    up = [g.symbol for g in predictions.up[:GENES_PER_GROUP]]
    down = [g.symbol for g in predictions.down[:GENES_PER_GROUP]]

    embedder = SentenceTransformerEmbedder()
    timer = Timer()

    # One embedding pass over the pool, shared by every embedding strategy: the strategies
    # differ in their queries, not in how the documents are embedded.
    started = time.perf_counter()
    keys = sorted(pool)
    # Exactly production's paper_text(): title, blank line, abstract.
    documents = [f"{pool[k]['title']}\n\n{pool[k]['abstract']}".strip() for k in keys]
    vectors = embedder.embed_documents(documents)
    pool_vectors = dict(zip(keys, vectors, strict=True))
    embed_seconds = time.perf_counter() - started
    print(f"embedded the pool in {embed_seconds:.1f}s")

    bm25 = BM25({k: f"{pool[k]['title']} {pool[k]['abstract']}" for k in keys})

    rankings: dict[str, dict[str, list[str]]] = {}
    for question in questions:
        qid, text = question["id"], question["question"]
        per_question: dict[str, list[str]] = {}

        for name in EMBEDDING_STRATEGIES:
            texts, diversity = strategy_texts(name, text, up, down)
            per_question[name] = timer.measure(
                name,
                embedding_rank,
                texts,
                pool_vectors,
                embedder,
                max(DEPTHS),
                diversity=diversity,
            )

        bm25_ranked = timer.measure("bm25", bm25.rank, text)
        per_question["bm25"] = [key for key, _ in bm25_ranked[: max(DEPTHS)]]

        # (D) equal-weight RRF of the lexical and semantic baselines.
        started = time.perf_counter()
        per_question["rrf_hybrid"] = rrf_fuse(
            per_question["bm25"], per_question["question_only"], k=max(DEPTHS)
        )
        timer.record("rrf_hybrid", time.perf_counter() - started)

        rankings[qid] = per_question
        print(f"  {qid}: ranked by {len(per_question)} strategies")

    out = args.out or (PHASE5A / f"ablation_{args.split}.json")
    out.write_text(
        json.dumps(
            {
                "schema": "perturbevidence.phase5a-ablation/1",
                "split": args.split,
                "note": (
                    "Rankings only. Relevance judgments and metrics are computed separately by "
                    "phase5a_metrics.py, so that ranking is not entangled with grading."
                ),
                "reproducibility": {
                    "pool_size": len(pool),
                    "corpus_manifest_sha256": sha256_text(
                        manifest_path.read_text(encoding="utf-8")
                    ),
                    "questions_sha256": sha256_text(args.questions.read_text(encoding="utf-8")),
                    "embedder": embedder.model_id,
                    "embedder_dim": embedder.dim,
                    "normalization": "L2 (the embedder normalizes; cosine == dot product)",
                    "tie_breaking": "score descending, then paper key ascending",
                    "genes_per_group": GENES_PER_GROUP,
                    "up_genes": up,
                    "down_genes": down,
                    "rrf_k": 60,
                    "depths_reported": list(DEPTHS),
                },
                "runtime_seconds": {
                    "pool_embedding": round(embed_seconds, 3),
                    "per_strategy_total": timer.summary(),
                },
                "rankings": rankings,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
