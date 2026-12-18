"""Phase 5B Experiments A and B, over the frozen 424-paper corpus. No network, no API.

Experiment A varies candidate generation with the ranking algorithm fixed. Experiment B
varies the ranking algorithm over an identical candidate set. Phase 5A could not tell those
apart, because ``per_text`` ties pool size to the number of ranking texts.

    python scripts/phase5b_experiments.py --cache <dir> --split development
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from phase5a_rankers import (  # noqa: E402
    BM25,
    RRF_K,
    load_pool,
    released_ranking_texts,
    rrf_fuse,
    select_with_diversity,
)

from src.models.embeddings import SentenceTransformerEmbedder  # noqa: E402
from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction  # noqa: E402

PHASE5B = ROOT / "benchmarks" / "phase5b"
PHASE4 = ROOT / "benchmarks" / "phase4"
GENES_PER_GROUP = 8
DEPTH = 20
#: Frozen in protocol.md before any result was seen.
PER_TEXT_CONFIGS = (("per_text_8", 8), ("per_text_16", 16), ("per_text_32", 32))
EQUAL_POOL_RANKERS = ("question_only", "question_context", "released_full", "bm25", "rrf_hybrid")


def peak_memory_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux reports kibibytes, macOS bytes.
    return usage / (1024 * 1024) if sys.platform == "darwin" else usage / 1024


def document_text(record: dict) -> str:
    """Exactly as production builds it: title, blank line, abstract."""
    return f"{record['title']}\n\n{record['abstract']}".strip()


def strategy_texts(name: str, question: str, up: list[str], down: list[str]) -> list[str]:
    released = released_ranking_texts(
        question, MYC_K562_CONTEXT.perturbation_target, MYC_K562_CONTEXT.cell_line, up, down
    )
    by_label = {t.label: t.text for t in released}
    if name == "question_only":
        return [by_label["question"]]
    if name == "question_context":
        return [by_label["question"], by_label["context"]]
    if name == "released_full":
        return [t.text for t in released]
    raise ValueError(name)


def embed_rank_pool(
    texts: list[str],
    pool_vectors: np.ndarray,
    keys: list[str],
    embedder,
    *,
    per_text: int | None,
) -> tuple[list[str], dict[str, dict[str, float]], dict[str, list[str]]]:
    """Rank by max similarity over ranking texts.

    ``per_text`` is the candidate-generation knob: each ranking text contributes only its top
    ``per_text`` papers to the candidate set. ``None`` means no narrowing at all, so every
    document in the corpus is scored -- the full-corpus arm.
    """
    scores: dict[str, dict[str, float]] = {}
    ranked: dict[str, list[str]] = {}
    for text in texts:
        query = embedder.embed_query(text)
        sims = pool_vectors @ np.asarray(query, dtype=np.float32)
        order = sorted(range(len(keys)), key=lambda i: -float(sims[i]))
        hits = order if per_text is None else order[:per_text]
        chosen = []
        for i in hits:
            key = keys[i]
            scores.setdefault(key, {})[text] = round(float(sims[i]), 4)
            chosen.append(key)
        ranked[text] = chosen
    return list(scores), scores, ranked


def best_of(scores: dict[str, dict[str, float]], key: str) -> float:
    return max(scores[key].values())


def rank_keys(scores: dict[str, dict[str, float]], ranked: dict[str, list[str]], k: int):
    """The released selection rule: one pick per ranking text, then fill by best score."""
    return select_with_diversity(ranked, scores, k, diversity=len(ranked))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--split", default="development", choices=["development", "reserved"])
    args = parser.parse_args(argv)

    questions = [
        q
        for q in json.loads((PHASE5B / "questions.json").read_text(encoding="utf-8"))["questions"]
        if q["split"] == args.split
    ]
    pool = load_pool(args.cache, PHASE4 / "corpus_manifest.json")
    keys = sorted(pool)
    predictions, _ = load_prediction()
    up = [g.symbol for g in predictions.up[:GENES_PER_GROUP]]
    down = [g.symbol for g in predictions.down[:GENES_PER_GROUP]]

    embedder = SentenceTransformerEmbedder()
    t0 = time.perf_counter()
    docs = [document_text(pool[k]) for k in keys]
    pool_vectors = np.asarray(embedder.embed_documents(docs), dtype=np.float32)
    embed_seconds = time.perf_counter() - t0
    print(f"embedded {len(keys)} documents in {embed_seconds:.1f}s")

    bm25 = BM25({k: document_text(pool[k]) for k in keys})

    experiment_a: dict = {}
    experiment_b: dict = {}

    for q in questions:
        qid, question = q["id"], q["question"]
        print(f"  {qid}", end="", flush=True)

        # ---------------- Experiment A: candidate generation varies, ranking fixed
        texts = strategy_texts("released_full", question, up, down)
        per_q_a = {}
        for name, per_text in (*PER_TEXT_CONFIGS, ("full_corpus", None)):
            t = time.perf_counter()
            _, scores, ranked = embed_rank_pool(
                texts, pool_vectors, keys, embedder, per_text=per_text
            )
            chosen = rank_keys(scores, ranked, DEPTH)
            per_q_a[name] = {
                "candidate_pool_size": len(scores),
                "ranking": chosen,
                "seconds": round(time.perf_counter() - t, 4),
            }
        experiment_a[qid] = per_q_a

        # ---------------- Experiment B: ranking varies, candidate set identical
        # The shared pool is every document reachable without narrowing, so no ranker is
        # handicapped by a restriction another ranker escapes.
        shared_pool = list(keys)
        shared_index = {k: i for i, k in enumerate(shared_pool)}
        per_q_b = {}
        # Complete orderings over the whole shared pool, kept whole so that fusion sees every
        # candidate. Truncating a fusion input to the reported depth would silently shrink the
        # hybrid's candidate set to the union of two top-``DEPTH`` lists -- the very inequality
        # this experiment exists to remove. C22 in corrections.md.
        semantic_full: dict[str, list[str]] = {}
        semantic_seconds: dict[str, float] = {}
        for name in ("question_only", "question_context", "released_full"):
            t = time.perf_counter()
            rtexts = strategy_texts(name, question, up, down)
            sims = np.full(len(shared_pool), -np.inf, dtype=np.float32)
            for text in rtexts:
                query = np.asarray(embedder.embed_query(text), dtype=np.float32)
                sims = np.maximum(sims, pool_vectors @ query)
            order = sorted(range(len(shared_pool)), key=lambda i: -float(sims[i]))
            full = [shared_pool[i] for i in order]
            elapsed = time.perf_counter() - t
            semantic_full[name] = full
            semantic_seconds[name] = elapsed
            per_q_b[name] = {
                "ranking": full[:DEPTH],
                "scored_candidates": len(shared_pool),
                "returned": len(full[:DEPTH]),
                "seconds": round(elapsed, 4),
            }

        t = time.perf_counter()
        bm_full = [key for key, _ in bm25.rank(question)]
        bm_seconds = time.perf_counter() - t
        per_q_b["bm25"] = {
            "ranking": bm_full[:DEPTH],
            "scored_candidates": len(shared_pool),
            "returned": len(bm_full[:DEPTH]),
            "seconds": round(bm_seconds, 4),
        }

        # Candidate-ID equality through the fusion inputs, asserted on the actual lists that
        # enter the fusion rather than on a count recorded beside them.
        fusion_inputs = {"released_full": semantic_full["released_full"], "bm25": bm_full}
        for name, ordering in fusion_inputs.items():
            assert set(ordering) == set(shared_pool), (qid, "fusion input ids", name)
            assert len(ordering) == len(shared_pool), (qid, "fusion input length", name)

        t = time.perf_counter()
        fused = rrf_fuse(*fusion_inputs.values(), k=DEPTH)
        fusion_seconds = time.perf_counter() - t
        standalone = semantic_seconds["released_full"] + bm_seconds + fusion_seconds
        per_q_b["rrf_hybrid"] = {
            "ranking": fused,
            "scored_candidates": len(shared_pool),
            "returned": len(fused),
            # The fusion step alone. Fusing is cheap; producing its inputs is not, so this
            # number must not be read as the cost of running the hybrid.
            "seconds": round(fusion_seconds, 4),
            "marginal_fusion_seconds": round(fusion_seconds, 4),
            # What it actually costs to run the hybrid from nothing: both complete rankings
            # plus the fusion.
            "standalone_seconds": round(standalone, 4),
            "standalone_components": {
                "released_full_seconds": round(semantic_seconds["released_full"], 4),
                "bm25_seconds": round(bm_seconds, 4),
                "fusion_seconds": round(fusion_seconds, 4),
            },
            "fusion_inputs": sorted(fusion_inputs),
            "fusion_input_candidates": {k: len(v) for k, v in fusion_inputs.items()},
            "fusion_input_ids_equal_shared_pool": True,
            "rrf_k": RRF_K,
        }

        # The equality the experiment turns on, asserted rather than assumed.
        for name, rec in per_q_b.items():
            assert rec["scored_candidates"] == len(shared_pool), (qid, name)
            assert all(k in shared_index for k in rec["ranking"]), (qid, name)
        experiment_b[qid] = per_q_b
    print()

    out = {
        "schema": "perturbevidence.phase5b-experiments/1",
        "split": args.split,
        "questions": [q["id"] for q in questions],
        "reproducibility": {
            "embedding_model": embedder.model_id,
            "pool_size": len(keys),
            "depth": DEPTH,
            "genes_per_group": GENES_PER_GROUP,
            "document_text": "f'{title}\\n\\n{abstract}'.strip() -- as production builds it",
            "tie_breaking": (
                "stable sort on score alone, matching production: ties keep insertion order "
                "and there is no key tie-break"
            ),
            "rrf_k": RRF_K,
            "bm25": {"k1": 1.5, "b": 0.75},
            "corpus_manifest_sha256_verified": True,
        },
        "performance": {
            "pool_embedding_seconds": round(embed_seconds, 2),
            "peak_memory_mb": round(peak_memory_mb(), 1),
        },
        "experiment_a_candidate_pool": experiment_a,
        "experiment_b_equal_pool": experiment_b,
        "equal_pool_guarantee": (
            "In Experiment B every ranker scored all "
            f"{len(keys)} documents and drew its results from that same set. This is the "
            "condition Phase 5A could not meet."
        ),
        "fusion_correction": (
            "The hybrid fuses the two complete orderings over all "
            f"{len(keys)} documents and truncates only afterwards. The first Phase 5B run fused "
            "two already-truncated top-20 lists, which held the hybrid to the union of those "
            "lists instead of the shared pool; those artifacts are kept under superseded/ and "
            "the defect is recorded as C22 in benchmarks/phase4/corrections.md. Candidate-ID "
            "equality is asserted on the lists that enter the fusion, not on a count beside "
            "them. rrf_hybrid reports marginal_fusion_seconds (the fusion step) and "
            "standalone_seconds (both complete rankings plus the fusion), because the fusion "
            "step alone understates what running the hybrid costs."
        ),
    }
    path = PHASE5B / f"experiments_{args.split}.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
