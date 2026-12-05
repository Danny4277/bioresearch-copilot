"""Build and query a literature index from Europe PMC.

    # Build (or extend) an index from a Europe PMC query
    python scripts/literature_index.py build "MYC AND K562 AND erythroid" --max-results 100

    # Ask it a question; prints the top papers and a numbered reference list
    python scripts/literature_index.py search "Does MYC loss drive erythroid differentiation?"

``--model hashing`` uses the offline test embedder. The default, EmbeddingGemma, needs
``pip install sentence-transformers`` and access to the gated model on Hugging Face.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.models.embeddings import DEFAULT_MODEL_ID, get_embedder  # noqa: E402
from src.retrieval import europe_pmc  # noqa: E402
from src.retrieval.vector_store import VectorStore  # noqa: E402
from src.utils.citations import format_references  # noqa: E402

DEFAULT_INDEX = Path("data/index")


def build(args: argparse.Namespace) -> None:
    embedder = get_embedder(args.model)
    meta = args.index / "meta.json"
    if meta.exists():
        store = VectorStore.load(args.index)
    else:
        dim = embedder.embed_query("dimension probe").shape[0]
        store = VectorStore(embedder.model_id, dim)
    papers = europe_pmc.search(args.query, max_results=args.max_results)
    added = store.add_papers(papers, embedder)
    store.save(args.index)
    print(f"{len(papers)} papers found, {added} new; index has {len(store)} at {args.index}")


def search(args: argparse.Namespace) -> None:
    store = VectorStore.load(args.index)
    embedder = get_embedder(store.model_id)
    hits = store.search_text(args.question, embedder, k=args.k)
    for i, h in enumerate(hits, start=1):
        print(f"[{i}] {h.score:.3f}  {h.paper.title}")
    print("\nReferences\n" + format_references([h.paper for h in hits]))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--index", type=Path, default=DEFAULT_INDEX, help="index directory")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="search Europe PMC and add the results to the index")
    b.add_argument("query")
    b.add_argument("--max-results", type=int, default=50)
    b.add_argument("--model", default=DEFAULT_MODEL_ID, help="embedder, or 'hashing'")
    b.set_defaults(func=build)
    s = sub.add_parser("search", help="find the papers closest to a question")
    s.add_argument("question")
    s.add_argument("-k", type=int, default=5)
    s.set_defaults(func=search)
    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
