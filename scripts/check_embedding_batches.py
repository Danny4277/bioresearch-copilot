"""Check that the embedding batch size changes neither the embeddings nor the ranking.

    python scripts/check_embedding_batches.py --save-papers papers.json   # fetch once
    python scripts/check_embedding_batches.py --papers papers.json        # compare

Embeds the same abstracts with EmbeddingGemma on CPU at each batch size (default 8 and
32), then runs the pipeline's own ranking (``retrieve_evidence``, k=12) on each runtime
index. Reports the largest element difference, the lowest cosine similarity between the
two embeddings of the same text, and whether the selected evidence, its order, and its
per-text rankings agree. Exit status 1 if the selected evidence or its order differs.

``--save-papers`` runs the hosted, bounded Europe PMC search once (four queries) and saves
the results to a local file outside the repository, so every comparison uses identical
inputs. Abstracts are third-party text: do not commit that file.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

QUESTION = "Does MYC knockdown drive erythroid differentiation in K562 cells?"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--papers", type=Path, help="papers saved by --save-papers")
    ap.add_argument("--save-papers", type=Path, help="fetch from Europe PMC and save here")
    ap.add_argument("--model", default="google/embeddinggemma-300m")
    ap.add_argument("--batch-sizes", default="8,32")
    args = ap.parse_args()

    from app import hosting_mode
    from src.pipelines.evidence import build_retrieval_plan, retrieve_evidence
    from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction
    from src.retrieval.europe_pmc import Paper

    predictions, _ = load_prediction()
    plan = build_retrieval_plan(QUESTION, predictions, MYC_K562_CONTEXT, 8)

    if args.save_papers:
        search = hosting_mode.bounded_search()
        fetched = {
            q: [p.to_dict() for p in search(q, max_results=25)] for q in plan.europe_pmc_queries
        }
        args.save_papers.write_text(json.dumps(fetched), encoding="utf-8")
        print(f"saved {sum(map(len, fetched.values()))} results to {args.save_papers}")
        return 0
    if not args.papers:
        ap.error("--papers or --save-papers is required")

    raw = json.loads(args.papers.read_text(encoding="utf-8"))
    fetched = {q: [Paper.from_dict(d) for d in ps] for q, ps in raw.items()}

    from src.models.embeddings import SentenceTransformerEmbedder
    from src.retrieval.vector_store import paper_text

    sizes = [int(s) for s in args.batch_sizes.split(",")]
    base = SentenceTransformerEmbedder(args.model, device="cpu")
    unique = list({p.key: p for ps in fetched.values() for p in ps}.values())
    texts = [paper_text(p) for p in unique] + [rt.text for rt in plan.ranking_texts]

    vectors, results = {}, {}
    for size in sizes:
        base.batch_size = size
        vectors[size] = np.vstack(
            [base.embed_documents(texts[: len(unique)])]
            + [base.embed_query(t)[None, :] for t in texts[len(unique) :]]
        )
        result = retrieve_evidence(
            plan,
            hosting_mode.runtime_store(base),
            base,
            fetch=True,
            search_fn=lambda q, max_results=25: fetched.get(q, []),
            k=12,
        )
        results[size] = result

    a, b = vectors[sizes[0]], vectors[sizes[1]]
    cosine = np.sum(a * b, axis=1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))
    ra, rb = results[sizes[0]], results[sizes[1]]
    keys_a = [e.key for e in ra.evidence]
    keys_b = [e.key for e in rb.evidence]
    score_diff = max(
        (abs(x.best_score - y.best_score) for x, y in zip(ra.evidence, rb.evidence, strict=False)),
        default=0.0,
    )
    n = len(unique)
    top8_same, full_same = [], []
    for i in range(len(plan.ranking_texts)):
        order_a = np.argsort(-(a[:n] @ a[n + i]), kind="stable")
        order_b = np.argsort(-(b[:n] @ b[n + i]), kind="stable")
        top8_same.append(bool(np.array_equal(order_a[:8], order_b[:8])))
        full_same.append(bool(np.array_equal(order_a, order_b)))
    report = {
        "platform": f"{platform.system()} {platform.machine()}",
        "python": platform.python_version(),
        "torch": sys.modules["torch"].__version__,
        "model": args.model,
        "batch_sizes": sizes,
        "texts_embedded": len(texts),
        "abstracts": len(unique),
        "max_abs_element_difference": float(np.max(np.abs(a - b))),
        "min_cosine_same_text": float(np.min(cosine)),
        "selected_evidence_identical": keys_a == keys_b,
        "evidence_ids_and_order_identical": [(e.evidence_id, e.key) for e in ra.evidence]
        == [(e.evidence_id, e.key) for e in rb.evidence],
        "max_best_score_difference": float(score_diff),
        "per_ranking_text_top8_identical": top8_same,
        "per_ranking_text_full_order_identical": full_same,
    }
    print(json.dumps(report, indent=2))
    return 0 if report["evidence_ids_and_order_identical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
