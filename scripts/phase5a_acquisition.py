"""Phase 5A: a bounded Europe PMC acquisition experiment. At most 40 search requests.

Ranking is settled before this runs: the question here is which *query configuration*
acquires relevant candidates, which is separate from which ranking strategy orders them.

The documented behaviour this is built on, checked 2026-12-16:
Europe PMC's REST search **already returns results by relevance by default**
(https://europepmc.org/RestfulWebService), and a `sort` parameter is available for any
single-valued field, e.g. `sort=P_PDATE_D desc`
(https://europepmc.org/docs/Europe_PMC_RESTful_Release_Notes.pdf).

That contradicts the hypothesis recorded in `docs/phase4/phase5_recommendations.md` R2, which
guessed that the absent sort parameter caused the corpus's recency skew. If the default is
relevance, a missing sort parameter cannot be the cause, and the skew has to come from the
queries themselves or from the corpus. This experiment tests that.

Publication dates use `firstPublicationDate` (online-first) where available, not the journal
issue year, because Phase 4 already found six records with 2027 issue dates that were all
first published online in 2026.

    python scripts/phase5a_acquisition.py --cache <dir> [--dry-run]

Abstracts are cached locally; only metadata, identifiers and checksums are committed.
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

from src.retrieval import europe_pmc  # noqa: E402

PHASE5A = ROOT / "benchmarks" / "phase5a"
MAX_REQUESTS = 40
PAUSE_SECONDS = 2.0
PER_QUERY = 25

#: The released plan's own queries for MYC/K562, as `build_retrieval_plan` writes them.
#: Arm A: what the system does today.
EXISTING_QUERIES = [
    "MYC AND K562",
    'MYC AND (knockdown OR CRISPRi OR depletion OR "loss of function" OR inhibition)',
    "MYC AND (ALAS2 OR HBZ OR GYPB OR HBG1 OR HBE1 OR SLC25A37 OR AHSP OR HBA2)",
    "MYC AND (WDR43 OR RRP1B OR TSR1 OR MRPL15 OR NOLC1 OR DCTPP1 OR VIM OR NPM1)",
]

#: Arm C: the question itself as the query, for a sample of the new questions. Tests whether
#: asking what the user asked beats asking about genes.
QUESTION_QUERIES = [
    ("P11", "K562 karyotype BCR-ABL chronic myeloid leukemia"),
    ("P14", "hemin induced erythroid differentiation K562 transcription factors"),
    ("P18", "nucleolar stress p53 ribosomal protein MDM2 TP53-null"),
    ("P21", "MYC ribosome biogenesis cell growth control"),
    ("P09", "MYC transcriptional amplifier global output"),
    ("P07", "CRISPRi MYC knockdown efficiency time course"),
]

#: Arm D: the same topics restricted to date windows, to see whether relevant older work
#: exists and is reachable. Not a preference for older papers: a test of reachability.
DATE_WINDOW_QUERIES = [
    ("MYC AND ribosome biogenesis AND growth", "FIRST_PDATE:[1990-01-01 TO 2005-12-31]"),
    ("MYC AND K562 AND differentiation", "FIRST_PDATE:[1990-01-01 TO 2005-12-31]"),
    ("MYC AND rRNA AND nucleolus", "FIRST_PDATE:[2006-01-01 TO 2015-12-31]"),
    ("K562 AND erythroid differentiation", "FIRST_PDATE:[1990-01-01 TO 2005-12-31]"),
]

#: Arm B: explicit sort, to confirm the documented default and show what changes.
SORT_QUERIES = [
    ("MYC AND K562", None),
    ("MYC AND K562", "P_PDATE_D desc"),
    ("MYC AND ribosome biogenesis AND growth", None),
    ("MYC AND ribosome biogenesis AND growth", "P_PDATE_D desc"),
]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Counter:
    """Hard cap at the request boundary, checked before each call."""

    def __init__(self, cap: int):
        self.cap = cap
        self.made = 0

    def check(self) -> None:
        if self.made >= self.cap:
            raise SystemExit(f"request cap reached: {self.made} of {self.cap}")
        self.made += 1


def run_query(
    counter: Counter,
    query: str,
    *,
    sort: str | None = None,
    arm: str,
    label: str,
) -> dict:
    """One search. Records the exact query, sort, returned ids, failures and the date."""
    counter.check()
    record: dict = {
        "arm": arm,
        "label": label,
        "query": query,
        "sort": sort,
        "requested_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "request_number": counter.made,
    }
    extra = {"sort": sort} if sort else {}
    try:
        papers = europe_pmc.search(
            query,
            max_results=PER_QUERY,
            timeout=90.0,
            retries=5,
            backoff=2.0,
            retry_timeouts=True,
            **extra,
        )
        record["error"] = None
    except europe_pmc.SearchIncomplete as exc:
        papers = exc.papers
        record["error"] = f"incomplete: {exc}"
    except TypeError as exc:
        # The client does not accept a sort parameter; recorded rather than worked around.
        record["error"] = f"client does not support sort: {exc}"
        record["returned"] = []
        return record
    except Exception as exc:
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["returned"] = []
        return record
    record["returned"] = [
        {
            "key": paper.key,
            "year": paper.year,
            "title": paper.title,
            "journal": paper.journal,
            "doi": paper.doi,
            "pmid": paper.pmid,
        }
        for paper in papers
    ]
    record["count"] = len(papers)
    record["_papers"] = papers  # cached locally by the caller; never committed
    time.sleep(PAUSE_SECONDS)
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true", help="plan only; make no request")
    parser.add_argument(
        "--arms", default=None, help="comma-separated arm prefixes to run, e.g. D_date_window"
    )
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    planned = (
        [("A_existing", q, None, q) for q in EXISTING_QUERIES]
        + [("B_sort", q, s, f"{q} | sort={s}") for q, s in SORT_QUERIES]
        + [("C_question", q, None, qid) for qid, q in QUESTION_QUERIES]
        + [
            ("D_date_window", f"({q}) AND ({w})", None, f"{q} | {w}")
            for q, w in DATE_WINDOW_QUERIES
        ]
    )
    if args.arms:
        wanted = tuple(args.arms.split(","))
        planned = [item for item in planned if item[0] in wanted]
    print(f"{len(planned)} queries planned, cap {MAX_REQUESTS}")
    if args.dry_run:
        for arm, query, sort, _label in planned:
            print(f"  [{arm}] {query}" + (f"  sort={sort}" if sort else ""))
        return 0
    if len(planned) > MAX_REQUESTS:
        raise SystemExit(f"{len(planned)} queries exceeds the cap of {MAX_REQUESTS}")

    counter = Counter(MAX_REQUESTS)
    records = []
    for arm, query, sort, label in planned:
        record = run_query(counter, query, sort=sort, arm=arm, label=label)
        records.append(record)
        status = record["error"] or f"{record.get('count', 0)} results"
        print(f"  [{arm}] {label[:60]}: {status}")

    # Abstracts to the local cache only; the committed artifact keeps metadata alone.
    args.cache.mkdir(parents=True, exist_ok=True)
    cached = 0
    with (args.cache / "abstracts.jsonl").open("a", encoding="utf-8") as fh:
        for record in records:
            for paper in record.pop("_papers", []):
                fh.write(
                    json.dumps(
                        {
                            "key": paper.key,
                            "title": paper.title,
                            "abstract": paper.abstract,
                            "authors": paper.authors,
                            "journal": paper.journal,
                            "year": paper.year,
                            "pmid": paper.pmid,
                            "doi": paper.doi,
                            "abstract_sha256": sha256_text(paper.abstract),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                cached += 1
    print(f"cached {cached} abstracts to {args.cache} (not committed)")

    out = args.out or (PHASE5A / "acquisition.json")
    out.write_text(
        json.dumps(
            {
                "schema": "perturbevidence.phase5a-acquisition/1",
                "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "requests_made": counter.made,
                "request_cap": MAX_REQUESTS,
                "per_query_limit": PER_QUERY,
                "documented_behaviour": {
                    "default_ordering": "relevance, per Europe PMC's own RESTful documentation",
                    "source": "https://europepmc.org/RestfulWebService",
                    "sort_parameter": "available for single-valued fields, e.g. P_PDATE_D desc",
                    "sort_source": (
                        "https://europepmc.org/docs/Europe_PMC_RESTful_Release_Notes.pdf"
                    ),
                    "corrects": (
                        "docs/phase4/phase5_recommendations.md R2 guessed the absent sort "
                        "parameter caused the recency skew. The default is already relevance, "
                        "so that hypothesis is wrong and is withdrawn."
                    ),
                },
                "arms": {
                    "A_existing": "the released plan's own queries",
                    "B_sort": "the same query with and without an explicit date sort",
                    "C_question": "the question itself as the query",
                    "D_date_window": "topic queries restricted to older date windows",
                },
                "records": records,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"\n{counter.made} requests made; wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
