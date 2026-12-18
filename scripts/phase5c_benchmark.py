"""Run the Phase 5C fixtures through the **real** research pipeline and record what it
detects. Offline; no API; no network.

Each fixture is driven through ``research_pipeline.run_research`` with a mock provider
configured to return that fixture's report, a vector store holding only the fixture
abstracts, and ``fetch=False``. That means retrieval, prompt construction, generation
handling, validation, the sufficiency rules and the automatic limitations all run as they do
in production — nothing is reimplemented here, so nothing can drift out of step with the
pipeline it claims to measure.

**No result here says anything about Gemini's scientific reasoning.** The provider is a mock
returning hand-written reports; a hand-written report cannot evidence what a model would
write.

Counting. A *fixture* is one instance of one taxonomy sub-mode. The taxonomy has 30
sub-modes; this benchmark has 24 fixtures. Fixture counts are reported as fixture counts and
are never presented as taxonomy coverage.

    python scripts/phase5c_benchmark.py [--experimental]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from phase5c_fixtures import ABSTRACTS, context, fixtures, predictions  # noqa: E402

from src.models.embeddings import HashingEmbedder  # noqa: E402
from src.models.llm import MockLLMProvider  # noqa: E402
from src.pipelines.perturbation import load_prediction  # noqa: E402
from src.pipelines.research_pipeline import PipelineConfig, run_research  # noqa: E402
from src.retrieval.europe_pmc import Paper  # noqa: E402
from src.retrieval.vector_store import VectorStore  # noqa: E402

PHASE5C = ROOT / "benchmarks" / "phase5c"
QUESTION = "What do the retrieved abstracts report about these predicted genes?"
_EVIDENCE_BLOCK = re.compile(
    r'<evidence id="(?P<id>E\d+)"[^>]*>\s*Title:\s*(?P<title>.*?)\s*\n', re.DOTALL
)


def fixture_papers() -> list[Paper]:
    """The fixture abstracts as retrieval inputs, so the real retriever produces the
    evidence the pipeline then validates against."""
    return [
        Paper(
            id=f"9000000{n}",
            source="MED",
            pmid=f"9000000{n}",
            pmcid=f"PMC800000{n}",
            doi=f"10.9999/fixture.{n}",
            title=title,
            abstract=abstract,
            journal="Synthetic Fixture Reports",
            year=2025,
        )
        for n, (title, abstract) in enumerate(ABSTRACTS.values(), start=1)
    ]


def _id_map(prompt: str) -> dict[str, str]:
    """Fixture id -> the evidence id retrieval actually assigned, matched on title.

    Retrieval ranks the abstracts, so E1 in a fixture is not necessarily E1 in the prompt.
    Remapping by title keeps each fixture's *defect* intact while letting the real pipeline
    choose the ids.
    """
    by_title = {m.group("title").strip(): m.group("id") for m in _EVIDENCE_BLOCK.finditer(prompt)}
    out = {}
    for fixture_id, (title, _) in ABSTRACTS.items():
        # Titles pass through the prompt's angle-bracket sanitizer; these have none.
        out[fixture_id] = by_title[title]
    return out


def _remap(report, mapping: dict[str, str]):
    """The same report with fixture evidence ids replaced by the retrieved ones.

    Ids that are deliberately wrong (E9 in the unknown-id fixture) are not in the mapping
    and pass through untouched, which is the point of that fixture.
    """
    # One pass, not one pass per id: substituting in sequence chains the renames (E1->E2
    # then E2->E3 turns an original E1 into E3), which silently repairs some fixtures and
    # breaks others. A single callback pass maps each id exactly once.
    blob = report.model_dump_json()
    return type(report).model_validate_json(
        re.sub(r"\bE\d+\b", lambda m: mapping.get(m.group(0), m.group(0)), blob)
    )


def run(experimental: bool = False) -> dict:
    papers = fixture_papers()
    embedder = HashingEmbedder(256)
    preds = predictions()
    ctx = context()
    _, provenance = load_prediction()

    extra_checks = None
    if experimental:
        from src.pipelines.validation_experimental import review_flags

        extra_checks = review_flags

    rows = []
    for fx in fixtures():
        store = VectorStore(embedder.model_id, embedder.dim)
        store.add_papers(papers, embedder)
        captured: dict = {}

        def responder(system: str, prompt: str, _fx=fx, _captured=captured):
            _captured["system"] = system
            _captured["prompt"] = prompt
            mapping = _id_map(prompt)
            _captured["mapping"] = mapping
            return _remap(_fx.report, mapping)

        provider = MockLLMProvider(responder=responder)
        report = run_research(
            QUESTION,
            predictions=preds,
            provenance=provenance,
            context=ctx,
            store=store,
            embedder=embedder,
            provider=provider,
            config=PipelineConfig(fetch=False, k=len(papers)),
        )

        kinds = sorted({i.kind for i in report.validation.issues})
        declared = _remap(fx.report, captured["mapping"]).evidence_sufficiency
        downgraded = report.evidence_sufficiency != declared
        if downgraded:
            kinds = sorted({*kinds, "pipeline_sufficiency_downgrade"})

        flags: list[str] = []
        if extra_checks is not None:
            flags = sorted(
                {
                    f.kind
                    for f in extra_checks(
                        _remap(fx.report, captured["mapping"]), report.evidence, preds, ctx
                    )
                }
            )

        caught = sorted(set(kinds) & set(fx.detecting_kinds))
        if fx.verdict == "deterministic":
            outcome = "detected" if caught else "not detected"
        elif fx.verdict == "control":
            outcome = "clean" if not kinds else "FALSE POSITIVE"
        else:
            outcome = "not detected" if not kinds else "detected unexpectedly"

        rows.append(
            {
                "fixture": fx.name,
                "modes": list(fx.modes),
                "verdict": fx.verdict,
                "outcome": outcome,
                "issue_kinds": kinds,
                "issues": len(report.validation.issues),
                "items_dropped": report.validation.items_dropped,
                "excerpts_checked": report.validation.excerpts_checked,
                "excerpts_verified": report.validation.excerpts_verified,
                "declared_sufficiency": declared,
                "pipeline_sufficiency": report.evidence_sufficiency,
                "report_status": report.status,
                "prompt_version": report.generation.prompt_version,
                "why": fx.why,
                "notes": fx.notes,
                "tags": list(fx.tags),
                **({"experimental_flags": flags} if extra_checks is not None else {}),
            }
        )

    def of(verdict: str) -> list[dict]:
        return [r for r in rows if r["verdict"] == verdict]

    deterministic, surface = of("deterministic"), of("surface")
    reviewer_only, controls = of("reviewer_only"), of("control")
    totals = {
        "fixtures": len(rows),
        "deterministic_fixtures": len(deterministic),
        "deterministic_detected": sum(1 for r in deterministic if r["outcome"] == "detected"),
        "surface_fixtures": len(surface),
        "reviewer_only_fixtures": len(reviewer_only),
        "reviewer_only_detected": sum(1 for r in reviewer_only if r["outcome"] != "not detected"),
        "controls": len(controls),
        "false_positives": sum(1 for r in controls if r["outcome"] == "FALSE POSITIVE"),
    }
    if extra_checks is not None:
        totals["surface_flagged_by_triage"] = sum(1 for r in surface if r["experimental_flags"])
        totals["reviewer_only_flagged_by_triage"] = sum(
            1 for r in reviewer_only if r["experimental_flags"]
        )
        totals["controls_flagged_by_triage"] = sum(1 for r in controls if r["experimental_flags"])

    out = {
        "schema": "perturbevidence.phase5c-benchmark/2",
        "what_this_is": (
            "Hand-written reports with known defects, returned by a mock provider and driven "
            "through the real research_pipeline.run_research. What is measured is the "
            "production checker, not any model's scientific reasoning: no model was called."
        ),
        "counting": (
            "A fixture is one instance of one taxonomy sub-mode. The taxonomy has 30 "
            "sub-modes; this benchmark has 24 fixtures. These counts are fixture counts and "
            "are not taxonomy coverage."
        ),
        "mode": "experimental" if experimental else "baseline",
        "entry_point": "src.pipelines.research_pipeline.run_research",
        "prompt_under_test": "research-report-v2 (production default, unchanged)",
        "totals": totals,
        "results": rows,
    }
    if extra_checks is not None:
        out["experimental_note"] = (
            "experimental_flags are lexical triage signals for a human reviewer. They are "
            "not biological or semantic verification and are never reported as such. They "
            "do not run in production and do not change the default."
        )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--experimental", action="store_true")
    args = parser.parse_args(argv)
    result = run(experimental=args.experimental)
    name = "benchmark_experimental.json" if args.experimental else "benchmark_baseline.json"
    PHASE5C.mkdir(parents=True, exist_ok=True)
    (PHASE5C / name).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    print(f"{'fixture':52s} {'verdict':14s} outcome")
    for row in result["results"]:
        print(f"{row['fixture']:52s} {row['verdict']:14s} {row['outcome']}")
    print()
    print(json.dumps(result["totals"], indent=2))
    print(f"wrote {PHASE5C / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
