"""Phase 4 Track B: rank the frozen pool with four systems, on identical inputs.

    python scripts/phase4_rankers.py --cache <dir>

The four systems, all ranking the same frozen candidate pool so that ranking quality is
separated from retrieval coverage:

1. ``europe_pmc_keyword`` — Europe PMC's own relevance order for that question's keyword
   query, as recorded in the corpus manifest. Papers outside that query's results are
   unranked, which is a coverage property and is reported as one.
2. ``bm25`` — a reproducible lexical baseline implemented here (Okapi BM25, k1=1.5,
   b=0.75) over title plus abstract, so there is no dependency to pin.
3. ``embeddinggemma_question`` — the production embedder scoring the question alone.
4. ``perturbevidence_full`` — the production strategy unchanged: the question, a context
   text, neutral gene texts and contrary probes, each contributing its best unchosen
   paper first, then filling by best score. This calls ``retrieve_evidence`` with
   ``fetch=False`` over an index built from the frozen pool, so it is the released code
   path, not a re-implementation.

Coverage is also reported for the retrieval the application would really do: which pool
papers its own Europe PMC queries returned at all.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PHASE4 = ROOT / "benchmarks" / "phase4"
DEPTH = 12  # the application's own k; also the pooling depth for annotation

from src.models.embeddings import SentenceTransformerEmbedder  # noqa: E402
from src.pipelines.evidence import build_retrieval_plan, retrieve_evidence  # noqa: E402
from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction  # noqa: E402
from src.retrieval.europe_pmc import Paper  # noqa: E402
from src.retrieval.vector_store import VectorStore  # noqa: E402

TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in TOKEN.findall(text)]


class BM25:
    """Okapi BM25 over the pool, written out so the baseline needs no extra package."""

    def __init__(self, documents: dict[str, str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.keys = list(documents)
        self.tokens = {k: tokenize(documents[k]) for k in self.keys}
        self.length = {k: len(v) for k, v in self.tokens.items()}
        self.avg_length = sum(self.length.values()) / max(1, len(self.keys))
        self.freq = {k: Counter(v) for k, v in self.tokens.items()}
        document_freq: Counter = Counter()
        for counts in self.freq.values():
            document_freq.update(counts.keys())
        n = len(self.keys)
        self.idf = {
            term: math.log(1 + (n - df + 0.5) / (df + 0.5)) for term, df in document_freq.items()
        }

    def score(self, query: str) -> dict[str, float]:
        out = {}
        terms = tokenize(query)
        for key in self.keys:
            counts, length = self.freq[key], self.length[key]
            total = 0.0
            for term in terms:
                f = counts.get(term, 0)
                if not f:
                    continue
                denominator = f + self.k1 * (1 - self.b + self.b * length / self.avg_length)
                total += self.idf.get(term, 0.0) * f * (self.k1 + 1) / denominator
            out[key] = total
        return out


def load_pool(manifest: dict, cache: Path) -> dict[str, Paper]:
    """Pool papers, with abstracts from the local cache, checked against the manifest."""
    texts = {}
    with (cache / "abstracts.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            record = json.loads(line)
            texts[record["key"]] = record
    import hashlib

    papers: dict[str, Paper] = {}
    mismatched = []
    for entry in manifest["papers"]:
        record = texts.get(entry["key"])
        if record is None:
            mismatched.append((entry["key"], "missing from cache"))
            continue
        digest = hashlib.sha256(record["abstract"].encode()).hexdigest()
        if digest != entry["abstract_sha256"]:
            mismatched.append((entry["key"], "abstract checksum differs"))
            continue
        source, identifier = entry["key"].split(":", 1)
        papers[entry["key"]] = Paper(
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
    if mismatched:
        raise SystemExit(f"pool does not match the manifest: {mismatched[:5]}")
    return papers


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--depth", type=int, default=DEPTH)
    args = p.parse_args(argv)

    manifest = json.loads((PHASE4 / "corpus_manifest.json").read_text(encoding="utf-8"))
    questions = json.loads((PHASE4 / "questions.json").read_text(encoding="utf-8"))["questions"]
    papers = load_pool(manifest, args.cache)
    keys = sorted(papers)
    print(f"pool: {len(keys)} papers, verified against the manifest")

    bm25 = BM25({k: f"{papers[k].title}\n{papers[k].abstract}" for k in keys})
    embedder = SentenceTransformerEmbedder()
    store = VectorStore(model_id=embedder.model_id, dim=embedder.dim)
    store.add_papers([papers[k] for k in keys], embedder)
    print(f"index: {len(store)} papers embedded with {embedder.model_id}")

    predictions, _ = load_prediction()
    application_queries = set(
        build_retrieval_plan("", predictions, MYC_K562_CONTEXT).europe_pmc_queries
    )
    reachable = {
        key
        for label, order in manifest["query_result_order"].items()
        if label.split(":", 1)[0] == "perturbevidence"
        for key in order
    }

    results = {
        "schema": "perturbevidence.phase4-rankings/1",
        "pool_size": len(keys),
        "depth": args.depth,
        "systems": {
            "europe_pmc_keyword": "Europe PMC relevance order for the question's keyword "
            "query (manifest order); papers that query did not return are unranked",
            "bm25": "Okapi BM25 (k1=1.5, b=0.75) over title and abstract, implemented in "
            "this script",
            "embeddinggemma_question": f"{embedder.model_id} similarity to the question alone",
            "perturbevidence_full": "the released retrieve_evidence strategy (question, "
            "context, neutral and contrary texts; diversity pass then best score)",
        },
        "application_retrieval_coverage": {
            "queries": sorted(application_queries),
            "pool_papers_reachable_by_the_application": len(reachable),
            "pool_size": len(keys),
            "share": round(len(reachable) / len(keys), 4),
            "note": "Coverage, not ranking: how much of the pooled literature the "
            "application's own fixed queries bring back at all. The ranking comparison "
            "below gives every system the whole pool.",
        },
        "rankings": {},
    }

    keyword_by_question = manifest["keyword_queries_by_question"]
    for question in questions:
        qid, text = question["id"], question["question"]
        keyword_label = f"keyword:{keyword_by_question[qid]}"
        europe_order = [k for k in manifest["query_result_order"].get(keyword_label, [])]

        scores = bm25.score(text)
        bm25_order = sorted(keys, key=lambda k: (-scores[k], k))

        hits = store.search_text(text, embedder, k=len(keys))
        embedding_order = [h.paper.key for h in hits]

        plan = build_retrieval_plan(text, predictions, MYC_K562_CONTEXT)
        full = retrieve_evidence(plan, store, embedder, fetch=False, k=args.depth)
        full_order = [e.key for e in full.evidence]

        results["rankings"][qid] = {
            "question": text,
            "split": question["split"],
            "europe_pmc_keyword": europe_order[: args.depth],
            "europe_pmc_keyword_returned": len(europe_order),
            "bm25": bm25_order[: args.depth],
            "embeddinggemma_question": embedding_order[: args.depth],
            "perturbevidence_full": full_order,
            "pooled_for_annotation": sorted(
                set(europe_order[: args.depth])
                | set(bm25_order[: args.depth])
                | set(embedding_order[: args.depth])
                | set(full_order)
            ),
        }
        print(
            f"{qid}: pooled {len(results['rankings'][qid]['pooled_for_annotation'])} "
            f"(epmc {len(europe_order[: args.depth])}, full {len(full_order)})"
        )

    path = PHASE4 / "rankings.json"
    path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    pooled = sorted({k for r in results["rankings"].values() for k in r["pooled_for_annotation"]})
    print(f"\n{len(pooled)} distinct papers need a relevance judgment")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
