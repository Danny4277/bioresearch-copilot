"""Phase 4C Stage 1: the four-report live pilot. Makes no request unless ``--live``.

    python scripts/phase4_live_pilot.py --cache <dir>            # mock dry run
    python scripts/phase4_live_pilot.py --cache <dir> --live     # authorized pilot only

Four reports, four questions, chosen to separate four behaviours:

* **Q06** direct experimental evidence,
* **Q10** contextual evidence classification,
* **Q14** residual/control interpretation and abstention,
* **Q01** insufficient direct evidence for the central erythroid claim.

Nothing in the production path is changed. The released ``PipelineConfig`` is used as it
ships, prompt ``research-report-v2`` unchanged, the original prediction, and the frozen
Phase 4 corpus with ``fetch=False`` so no new literature is retrieved.

Request accounting, which is the point of this script:

* Every call that reaches the provider is counted **at the provider boundary**, by wrapping
  ``generate_json`` — not inferred from the number of reports.
* The SDK's own retries are already pinned off in production (``HttpRetryOptions(attempts=1)``
  in ``src/models/llm.py``), so one ``generate_json`` is one outbound HTTP call.
* The provider's own transient-error retry loop is set to **zero** for the pilot, so no
  untracked request can occur. With the production ``max_attempts = 2``, four reports cost
  at most eight requests, which is the authorized cap.
* The cap is enforced **before** each call. Exceeding it raises rather than continuing.
* Model-discovery requests are counted separately. This script makes none.

Hard stops: the request cap, an unrecoverable API error, a returned model that is not the
requested one, and any mismatch between the evidence actually used and the frozen rankings.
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
sys.path.insert(0, str(ROOT / "scripts"))
PHASE4 = ROOT / "benchmarks" / "phase4"
LIVE = PHASE4 / "live"

MAX_REPORTS = 4
MAX_GENERATION_REQUESTS = 8
PILOT_QUESTIONS = ("Q06", "Q10", "Q14", "Q01")

from src.models.embeddings import SentenceTransformerEmbedder  # noqa: E402
from src.models.llm import GeminiProvider, MockLLMProvider  # noqa: E402
from src.pipelines import research_pipeline  # noqa: E402
from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction  # noqa: E402
from src.retrieval.europe_pmc import Paper  # noqa: E402
from src.retrieval.vector_store import VectorStore  # noqa: E402


class RequestCap(RuntimeError):
    """Raised before a call that would exceed the authorized cap."""


class CountingProvider:
    """Wraps a provider and counts every call that reaches the provider boundary."""

    def __init__(self, inner, cap: int):
        self._inner = inner
        self._cap = cap
        self.generation_requests = 0
        self.model_discovery_requests = 0
        self.log: list[dict] = []

    @property
    def name(self):
        return self._inner.name

    @property
    def model_id(self):
        return self._inner.model_id

    def generate_json(self, **kwargs):
        if self.generation_requests >= self._cap:
            raise RequestCap(
                f"refusing request {self.generation_requests + 1}: the authorized cap is "
                f"{self._cap} generation requests"
            )
        self.generation_requests += 1
        started = time.monotonic()
        entry: dict = {"request": self.generation_requests, "outcome": None}
        try:
            response = self._inner.generate_json(**kwargs)
        except Exception as exc:  # recorded, then re-raised: no silent retry here
            entry["outcome"] = f"error: {type(exc).__name__}"
            entry["seconds"] = round(time.monotonic() - started, 3)
            self.log.append(entry)
            raise
        entry["outcome"] = "ok"
        entry["seconds"] = round(time.monotonic() - started, 3)
        entry["returned_model"] = getattr(response, "model_version", None)
        usage = getattr(response, "usage", None)
        entry["usage"] = dict(usage) if isinstance(usage, dict) else usage
        self.log.append(entry)
        return response


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_pool(cache: Path) -> dict[str, Paper]:
    """The frozen pool, abstracts from the local cache, each checked against the manifest."""
    manifest = json.loads((PHASE4 / "corpus_manifest.json").read_text(encoding="utf-8"))
    texts = {}
    with (cache / "abstracts.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            record = json.loads(line)
            texts[record["key"]] = record
    papers: dict[str, Paper] = {}
    for entry in manifest["papers"]:
        record = texts.get(entry["key"])
        if record is None:
            raise SystemExit(f"{entry['key']} missing from the cache")
        if sha256_text(record["abstract"]) != entry["abstract_sha256"]:
            raise SystemExit(f"{entry['key']} abstract checksum differs from the manifest")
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
    return papers


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--cache", type=Path, required=True, help="the abstract cache directory")
    p.add_argument(
        "--live",
        action="store_true",
        help="make real requests; without it the mock provider runs and nothing is sent",
    )
    args = p.parse_args(argv)

    questions = {
        q["id"]: q
        for q in json.loads((PHASE4 / "questions.json").read_text(encoding="utf-8"))["questions"]
    }
    rankings = json.loads((PHASE4 / "rankings.json").read_text(encoding="utf-8"))
    baseline = json.loads((PHASE4 / "baseline.json").read_text(encoding="utf-8"))

    papers = load_pool(args.cache)
    embedder = SentenceTransformerEmbedder()
    store = VectorStore(model_id=embedder.model_id, dim=embedder.dim)
    store.add_papers([papers[k] for k in sorted(papers)], embedder)

    predictions, provenance = load_prediction()
    # Released settings. fetch=False is the only departure and is required by the
    # authorization: the frozen pool only, no new literature.
    config = research_pipeline.PipelineConfig(fetch=False)

    if research_pipeline.prompt_template_sha256() != baseline["prompt"]["template_sha256"]:
        raise SystemExit("prompt template hash differs from the frozen baseline; stopping")
    if research_pipeline.PROMPT_VERSION != "research-report-v2":
        raise SystemExit(f"prompt version is {research_pipeline.PROMPT_VERSION}; stopping")

    if args.live:
        # max_retries=0: no untracked transient-error retry. With max_attempts=2 the cap of
        # 8 requests is exactly four reports' worth.
        inner = GeminiProvider(max_retries=0)
    else:
        inner = MockLLMProvider()
    provider = CountingProvider(inner, MAX_GENERATION_REQUESTS)

    LIVE.mkdir(parents=True, exist_ok=True)
    run: dict = {
        "schema": "perturbevidence.phase4c-pilot/1",
        "mode": "live" if args.live else "mock-dry-run",
        "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "authorization": {
            "max_reports": MAX_REPORTS,
            "max_generation_requests": MAX_GENERATION_REQUESTS,
            "counted_at": "the provider boundary (generate_json), not inferred from reports",
            "sdk_retries": "pinned off in production via HttpRetryOptions(attempts=1)",
            "provider_retry_loop": "max_retries=0 for this run, so no untracked request can occur",
        },
        "reproducibility": {
            "commit": baseline["released"]["commit"],
            "head": baseline.get("head"),
            "prompt_version": research_pipeline.PROMPT_VERSION,
            "prompt_template_sha256": research_pipeline.prompt_template_sha256(),
            "system_prompt_sha256": sha256_text(research_pipeline.SYSTEM_PROMPT),
            "requested_model": provider.model_id,
            "embedder": embedder.model_id,
            "corpus_manifest_sha256": sha256_text(
                (PHASE4 / "corpus_manifest.json").read_text(encoding="utf-8")
            ),
            "pool_size": len(papers),
            "prediction": baseline["prediction"],
            "settings": {
                "k": config.k,
                "fetch": config.fetch,
                "max_abstract_chars": config.max_abstract_chars,
                "max_output_tokens": config.max_output_tokens,
                "temperature": config.temperature,
                "max_attempts": config.max_attempts,
            },
        },
        "reports": [],
        "stopped_early": None,
    }

    for qid in PILOT_QUESTIONS:
        question = questions[qid]["question"]
        expected = rankings["rankings"][qid]["perturbevidence_full"]
        print(f"\n{qid}: {question}")
        try:
            report = research_pipeline.run_research(
                question,
                predictions=predictions,
                provenance=provenance,
                context=MYC_K562_CONTEXT,
                store=store,
                embedder=embedder,
                provider=provider,
                config=config,
            )
        except RequestCap as exc:
            run["stopped_early"] = f"request cap: {exc}"
            print(f"  STOPPED: {exc}")
            break
        except Exception as exc:
            run["stopped_early"] = f"{type(exc).__name__}: {exc}"
            print(f"  STOPPED: {type(exc).__name__}: {exc}")
            break

        used = [item.key for item in report.evidence]
        matches = used == expected
        entry = {
            "question_id": qid,
            "question": question,
            "evidence_keys": used,
            "matches_frozen_ranking": matches,
            "status": report.status,
            "evidence_sufficiency": report.evidence_sufficiency,
            "generation": {
                "requested_model": report.generation.requested_model,
                "returned_model_version": report.generation.returned_model_version,
                "prompt_version": report.generation.prompt_version,
                "attempts": report.generation.attempts,
                "usage": report.generation.usage,
                "latency_seconds": getattr(report.generation, "latency_seconds", None),
            },
            "validation": {
                "issues": report.validation.issues,
                "items_checked": report.validation.items_checked,
                "items_dropped": report.validation.items_dropped,
                "excerpts_checked": report.validation.excerpts_checked,
                "excerpts_verified": report.validation.excerpts_verified,
                "relationship_counts": report.validation.relationship_counts,
            },
            "counts": {
                "published_evidence": len(report.published_evidence),
                "interpretations": len(report.interpretations),
                "hypotheses": len(report.hypotheses),
                "limitations": len(report.limitations),
            },
        }
        run["reports"].append(entry)
        print(f"  evidence matches the frozen ranking: {matches}")
        print(f"  requests so far: {provider.generation_requests}/{MAX_GENERATION_REQUESTS}")
        if not matches:
            run["stopped_early"] = f"{qid}: evidence does not match the frozen ranking"
            print("  STOPPED: evidence does not match the frozen ranking")
            break
        if args.live:
            returned = report.generation.returned_model_version
            if returned and returned != provider.model_id:
                run["stopped_early"] = f"{qid}: returned model {returned!r} was not requested"
                print(f"  STOPPED: returned model {returned!r}")
                break
            # Sanitized full report, under the repository's publication-content policy.
            path = LIVE / f"report_{qid}.json"
            body = json.loads(report.model_dump_json())
            for item in body.get("evidence", []):
                item.pop("abstract", None)
            path.write_text(
                json.dumps(
                    {
                        "kind": "phase4c_live_pilot",
                        "content_policy": (
                            "Abstracts removed. Kept: titles, authors, journals, identifiers, "
                            "links, retrieval scores and the short verified excerpts quoted in "
                            "the report. No credentials."
                        ),
                        "report": body,
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

    run["finished_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run["requests_made"] = {
        "generation": provider.generation_requests,
        "model_discovery": provider.model_discovery_requests,
        "total_to_the_provider": provider.generation_requests + provider.model_discovery_requests,
        "cap": MAX_GENERATION_REQUESTS,
        "within_cap": provider.generation_requests <= MAX_GENERATION_REQUESTS,
    }
    run["request_log"] = provider.log
    totals: dict[str, int] = {}
    for entry in run["reports"]:
        for key, value in (entry["generation"]["usage"] or {}).items():
            if isinstance(value, int):
                totals[key] = totals.get(key, 0) + value
    run["token_usage_total"] = totals

    name = "pilot_run.json" if args.live else "pilot_dry_run.json"
    (LIVE / name).write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    print(
        f"\n{len(run['reports'])} report(s); "
        f"{provider.generation_requests}/{MAX_GENERATION_REQUESTS} generation requests"
    )
    print(f"wrote {LIVE / name}")
    return 1 if run["stopped_early"] else 0


if __name__ == "__main__":
    sys.exit(main())
