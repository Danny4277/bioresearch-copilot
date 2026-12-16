"""Phase 4 Track B: build the frozen candidate pool from Europe PMC.

    python scripts/phase4_corpus.py --out-cache <dir>

Three query families, so the pool is not defined by the system under evaluation:

1. PerturbEvidence's own retrieval queries for this prediction (``build_retrieval_plan``);
2. conventional keyword queries, one per evaluation question;
3. a few broader biological queries.

Papers are stored as a **manifest of identifiers and bibliographic metadata** in
``benchmarks/phase4/corpus_manifest.json``: Europe PMC key, PMID, PMCID, DOI, title,
journal, year, open-access flag, and the sha256 of the abstract text. **Abstracts are not
committed.** Europe PMC states that copyright holders keep reproduction and
redistribution rights, so the abstract text stays in a local cache outside the repository
and is re-fetched by identifier with ``--refetch``. The checksums make a re-fetch
verifiable.

Rate limits are respected: the project's own client, one query at a time, with a pause
between queries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PHASE4 = ROOT / "benchmarks" / "phase4"
MANIFEST = PHASE4 / "corpus_manifest.json"
PAUSE_SECONDS = 2.0
MAX_PER_QUERY = 25

from src.pipelines.evidence import build_retrieval_plan  # noqa: E402
from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction  # noqa: E402
from src.retrieval import europe_pmc  # noqa: E402

#: One conventional keyword query per evaluation question, written as a literature
#: searcher would write it, independently of how the application builds its queries.
KEYWORD_QUERIES = {
    "Q01": "MYC AND K562 AND erythroid differentiation",
    "Q02": "MYC AND ribosome biogenesis AND leukemia",
    "Q03": "MYC AND RNA polymerase III",
    "Q04": "glycophorin AND erythroid differentiation AND MYC",
    "Q05": "NOLC1 OR WDR43 AND nucleolar AND MYC",
    "Q06": "CRISPRi AND MYC AND K562 AND transcriptome",
    "Q07": "MYC knockdown AND leukemia cell lines AND gene expression",
    "Q08": "MYC AND K562 AND differentiation AND proliferation",
    "Q09": "MYC AND hemoglobin AND K562",
    "Q10": "MYC AND rRNA processing AND nucleolus",
    "Q11": "MYC AND GATA1 OR KLF1 AND erythroid",
    "Q12": "Perturb-seq AND genome-scale AND CRISPR interference",
    "Q13": "SLC25A37 AND mitoferrin AND erythroid",
    "Q14": "vimentin AND K562 AND MYC",
}

#: Broader context, so the pool contains work the targeted queries would miss.
BROAD_QUERIES = (
    "MYC target genes transcriptional programme",
    "erythroleukemia differentiation transcription factors",
    "CRISPR interference single-cell transcriptomics screen",
)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def plan_queries() -> list[str]:
    predictions, _ = load_prediction()
    plan = build_retrieval_plan("", predictions, MYC_K562_CONTEXT)
    return plan.europe_pmc_queries


def collect(queries: dict[str, list[str]], pause: float) -> tuple[dict, dict]:
    """Run every query once; keep each paper's first sighting and every query that found it."""
    papers: dict[str, object] = {}
    found_by: dict[str, list[str]] = {}
    order: dict[str, list[str]] = {}
    errors: list[str] = []
    for family, qs in queries.items():
        for query in qs:
            label = f"{family}:{query}"
            try:
                hits = europe_pmc.search(
                    query,
                    max_results=MAX_PER_QUERY,
                    timeout=90.0,
                    retries=5,
                    backoff=2.0,
                    retry_timeouts=True,
                )
            except europe_pmc.SearchIncomplete as e:  # keep the pages that arrived
                hits = e.papers
                errors.append(f"{label}: cut short after {len(hits)} papers: {e}")
                print(f"  PARTIAL {label}: {len(hits)}", file=sys.stderr)
            except Exception as e:  # recorded, never silently dropped
                errors.append(f"{label}: {type(e).__name__}: {e}")
                print(f"  FAILED {label}: {type(e).__name__}", file=sys.stderr)
                continue
            order[label] = [p.key for p in hits]
            for paper in hits:
                papers.setdefault(paper.key, paper)
                found_by.setdefault(paper.key, []).append(label)
            print(f"  {label}: {len(hits)}")
            time.sleep(pause)
    return {"papers": papers, "found_by": found_by, "order": order}, {"errors": errors}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument(
        "--out-cache",
        type=Path,
        required=True,
        help="directory outside the repository for the abstract cache",
    )
    p.add_argument("--pause", type=float, default=PAUSE_SECONDS)
    args = p.parse_args(argv)
    args.out_cache.mkdir(parents=True, exist_ok=True)

    queries = {
        "perturbevidence": plan_queries(),
        "keyword": list(KEYWORD_QUERIES.values()),
        "broad": list(BROAD_QUERIES),
    }
    print("querying Europe PMC")
    collected, status = collect(queries, args.pause)
    papers, found_by, order = collected["papers"], collected["found_by"], collected["order"]

    manifest = {
        "schema": "perturbevidence.phase4-corpus/1",
        "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "Europe PMC RESTful Web Service (https://europepmc.org/RestfulWebService)",
        "redistribution": (
            "Identifiers and bibliographic metadata only. Abstract text is NOT committed: "
            "Europe PMC states that copyright holders retain reproduction and "
            "redistribution rights (https://europepmc.org/Copyright). Each entry carries "
            "the sha256 of the abstract as retrieved, so a re-fetch can be verified."
        ),
        "queries": queries,
        "keyword_queries_by_question": KEYWORD_QUERIES,
        "max_results_per_query": MAX_PER_QUERY,
        "errors": status["errors"],
        "papers": [
            {
                "key": key,
                "pmid": paper.pmid,
                "pmcid": paper.pmcid,
                "doi": paper.doi,
                "title": paper.title,
                "journal": paper.journal,
                "year": paper.year,
                "is_open_access": paper.is_open_access,
                "abstract_sha256": sha256_text(paper.abstract),
                "abstract_chars": len(paper.abstract),
                "found_by": sorted(found_by[key]),
            }
            for key, paper in sorted(papers.items())
        ],
        "query_result_order": order,
    }
    PHASE4.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    cache = args.out_cache / "abstracts.jsonl"
    with cache.open("w", encoding="utf-8") as fh:
        for key, paper in sorted(papers.items()):
            fh.write(
                json.dumps(
                    {
                        "key": key,
                        "title": paper.title,
                        "abstract": paper.abstract,
                        "journal": paper.journal,
                        "year": paper.year,
                        "authors": paper.authors,
                        "pmid": paper.pmid,
                        "doi": paper.doi,
                    }
                )
                + "\n"
            )
    print(f"\n{len(papers)} unique papers from {sum(len(v) for v in queries.values())} queries")
    print(f"wrote {MANIFEST}")
    print(f"abstract cache (not committed): {cache}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
