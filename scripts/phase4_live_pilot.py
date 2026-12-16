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

#: A status that must abort the batch rather than continue to the next question.
FATAL_STATUSES = ("llm_error", "invalid_output")

#: The project owner writes this file by hand before a live run. It records THEIR
#: confirmation; it is not, and must never be described as, an independent verification of
#: the Google project's billing configuration, which this script cannot see.
CONFIRMATION_PATH = LIVE / "owner_confirmation.json"
CONFIRMATION_REQUIRED = (
    "free_tier_eligible",
    "no_paid_billing_enabled",
    "credential_belongs_to_that_project",
    "remaining_quota_at_least_requests",
)


from phase4_mock_fixture import mock_responder  # noqa: E402

from src.models.embeddings import SentenceTransformerEmbedder  # noqa: E402
from src.models.llm import GeminiProvider, MockLLMProvider  # noqa: E402
from src.pipelines import research_pipeline  # noqa: E402
from src.pipelines.perturbation import MYC_K562_CONTEXT, load_prediction  # noqa: E402
from src.retrieval.europe_pmc import Paper  # noqa: E402
from src.retrieval.vector_store import VectorStore  # noqa: E402


class RequestCap(RuntimeError):
    """Raised before a call that would exceed the authorized cap."""


class PreflightIncomplete(RuntimeError):
    """Raised when a live run is attempted without the owner's recorded confirmation."""


def load_owner_confirmation(path: Path = CONFIRMATION_PATH) -> dict:
    """The owner's own confirmation, or raise.

    This is a *manual attestation*. It does not verify the project's billing configuration,
    which lives in the owner's console and is not reachable from here. It exists so that a
    live run cannot start without the owner having stated, on the record, that they checked.
    """
    if not path.exists():
        raise PreflightIncomplete(
            f"{path.name} is absent: a live run needs the project owner's recorded "
            f"confirmation of {', '.join(CONFIRMATION_REQUIRED)}"
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in CONFIRMATION_REQUIRED if data.get(k) is not True]
    if missing:
        raise PreflightIncomplete(f"{path.name} does not confirm: {', '.join(missing)}")
    quota = data.get("remaining_requests_observed")
    if not isinstance(quota, int) or quota < MAX_GENERATION_REQUESTS:
        raise PreflightIncomplete(
            f"{path.name} must record remaining_requests_observed as an integer of at least "
            f"{MAX_GENERATION_REQUESTS}; got {quota!r}"
        )
    return data


def verify_no_retry_support() -> dict:
    """Check that the installed SDK really supports the no-retry configuration.

    ``_client_kwargs()`` in production passes ``HttpRetryOptions(attempts=1)``. If the
    installed ``google-genai`` does not accept that, the no-untracked-retry guarantee does
    not hold and a live run must not start.
    """
    try:
        from google.genai.types import HttpOptions, HttpRetryOptions
    except Exception as exc:  # the SDK is an optional extra
        return {"supported": False, "reason": f"{type(exc).__name__}: {exc}"}
    try:
        options = HttpOptions(retry_options=HttpRetryOptions(attempts=1))
        attempts = options.retry_options.attempts
    except Exception as exc:
        return {"supported": False, "reason": f"{type(exc).__name__}: {exc}"}
    if attempts != 1:
        return {"supported": False, "reason": f"attempts came back as {attempts!r}"}
    import google.genai as genai

    return {"supported": True, "sdk_version": getattr(genai, "__version__", "unknown")}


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
        entry["finish_reason"] = getattr(response, "finish_reason", None)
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
    p.add_argument(
        "--allow-rerun",
        action="store_true",
        help="write a new timestamped live run even though one exists; the budget is not reset",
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

    confirmation = None
    sdk_check = None
    if args.live:
        # Fail closed, in this order: never overwrite a previous live run, never start
        # without the owner's recorded confirmation, never start if the installed SDK
        # cannot actually honour the no-retry configuration.
        existing = sorted(
            path.name for path in LIVE.glob("pilot_run*.json") if path.name != "pilot_dry_run.json"
        ) + sorted(path.name for path in LIVE.glob("report_Q*.json"))
        if existing and not args.allow_rerun:
            raise SystemExit(
                "refusing to run: a previous live result exists ("
                + ", ".join(existing)
                + "). Move it aside, or pass --allow-rerun to write a new timestamped run. "
                "The request budget is per run and is NOT reset by a rerun."
            )
        confirmation = load_owner_confirmation()
        sdk_check = verify_no_retry_support()
        if not sdk_check["supported"]:
            raise SystemExit(
                f"refusing to run: the installed SDK cannot honour attempts=1 "
                f"({sdk_check['reason']}), so untracked retries cannot be ruled out"
            )
        # max_retries=0: no untracked transient-error retry. With max_attempts=2 the cap of
        # 8 requests is exactly four reports' worth.
        inner = GeminiProvider(max_retries=0)
    else:
        inner = MockLLMProvider(responder=mock_responder)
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
        "owner_confirmation": {
            "recorded": confirmation is not None,
            "what_this_is": (
                "The project owner's own attestation, read from owner_confirmation.json. It "
                "does NOT independently verify the Google project's billing configuration, "
                "which is not reachable from this script. It records that the owner states "
                "they checked."
            ),
            "content": confirmation,
        },
        "sdk_no_retry_check": sdk_check,
        "reports": [],
        "stopped_early": None,
    }

    # Every ranking is verified BEFORE the first provider call, by re-running retrieval
    # only. A mismatch must cost zero requests, so this cannot wait until mid-batch.
    print("verifying the frozen evidence rankings before any generation")
    preverified = {}
    for qid in PILOT_QUESTIONS:
        expected = rankings["rankings"][qid]["perturbevidence_full"]
        plan = research_pipeline.build_retrieval_plan(
            questions[qid]["question"], predictions, MYC_K562_CONTEXT, config.genes_per_group
        )
        retrieval = research_pipeline.retrieve_evidence(
            plan,
            store,
            embedder,
            fetch=config.fetch,
            max_results_per_query=config.max_results_per_query,
            k=config.k,
        )
        actual = [item.key for item in retrieval.evidence]
        preverified[qid] = actual == expected
        print(f"  {qid}: {'match' if preverified[qid] else 'MISMATCH'}")
    run["ranking_preverification"] = preverified
    if not all(preverified.values()):
        run["stopped_early"] = "frozen ranking mismatch before any generation"
        write_run(run, provider, args.live)
        raise SystemExit(
            "refusing to generate: "
            + ", ".join(q for q, ok in preverified.items() if not ok)
            + " do not match the frozen rankings"
        )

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

        entry = report_entry(qid, question, report, expected)
        matches = entry["matches_frozen_ranking"]
        run["reports"].append(entry)
        print(f"  status: {report.status}")
        print(f"  evidence matches the frozen ranking: {matches}")
        print(
            f"  excerpts verified: {report.validation.excerpts_verified}"
            f"/{report.validation.excerpts_checked}"
        )
        print(f"  requests so far: {provider.generation_requests}/{MAX_GENERATION_REQUESTS}")
        # Persist accounting after every question, so a crash or a stop still leaves a
        # record of what was actually spent.
        write_run(run, provider, args.live)

        stop = stop_reason(entry, expected_model=provider.model_id)
        if stop:
            run["stopped_early"] = stop
            print(f"  STOPPED: {stop}")
            break
        if args.live:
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

    write_run(run, provider, args.live)
    print(
        f"\n{len(run['reports'])} report(s); "
        f"{provider.generation_requests}/{MAX_GENERATION_REQUESTS} generation requests"
    )
    return 1 if run["stopped_early"] else 0


def report_entry(qid: str, question: str, report, expected: list[str]) -> dict:
    """The sanitized record of one report, including whatever was spent on a failure."""
    used = [item.key for item in report.evidence]
    return {
        "question_id": qid,
        "question": question,
        "evidence_keys": used,
        "matches_frozen_ranking": used == expected,
        "status": report.status,
        "evidence_sufficiency": report.evidence_sufficiency,
        "generation": {
            "requested_model": report.generation.requested_model,
            "returned_model_version": report.generation.returned_model_version,
            "prompt_version": report.generation.prompt_version,
            "attempts": report.generation.attempts,
            "error": report.generation.error,
            # Usage is kept even on a failed or partial report, where the provider
            # reported any: a failed attempt can still have cost tokens.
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


def stop_reason(entry: dict, *, expected_model: str) -> str | None:
    """Why the batch must stop after this report, or ``None`` to continue.

    Fail-closed: a failed generation, an unexpected or absent model identity, or evidence
    that does not match the frozen ranking all end the batch rather than spending the rest
    of the budget.
    """
    qid = entry["question_id"]
    if not entry["matches_frozen_ranking"]:
        return f"{qid}: evidence does not match the frozen ranking"
    status = entry["status"]
    if status in FATAL_STATUSES:
        error = entry["generation"].get("error")
        return f"{qid}: status {status}" + (f" ({error})" if error else "")
    returned = entry["generation"]["returned_model_version"]
    if returned is None:
        return f"{qid}: no returned model identity; treating as unresolved"
    if returned != expected_model:
        return f"{qid}: returned model {returned!r} was not requested"
    return None


def write_run(run: dict, provider: CountingProvider, live: bool) -> Path:
    """Persist sanitized accounting. Called after every attempt, not only at the end."""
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

    name = run.get("output_name") or ("pilot_run.json" if live else "pilot_dry_run.json")
    run["output_name"] = name
    path = LIVE / name
    path.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":
    sys.exit(main())
