"""Run the Phase 5C fixtures through the production validation pipeline and record what it
detects. Offline; no API; no network.

Nothing here calls a model. The fixtures are hand-written reports with known defects, and
what is measured is the behaviour of ``src.pipelines.validation.validate_report`` and the
pipeline's own sufficiency rules — the code that runs on every real report. **No result in
this benchmark says anything about Gemini's scientific reasoning**: no Gemini output was
involved, and a mock or hand-written report cannot evidence a model's ability.

    python scripts/phase5c_benchmark.py [--experimental]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from phase5c_fixtures import context, evidence, fixtures, predictions  # noqa: E402

from src.pipelines.research_pipeline import PipelineConfig  # noqa: E402
from src.pipelines.validation import validate_report  # noqa: E402

PHASE5C = ROOT / "benchmarks" / "phase5c"


def pipeline_sufficiency(report, cleaned, n_evidence: int, config: PipelineConfig) -> str:
    """The sufficiency rules ``run_research`` applies after validation, reproduced exactly.

    Kept in step with research_pipeline.run_research by
    ``tests/test_phase5c_benchmark.py::test_the_sufficiency_rules_match_the_pipeline``.
    """
    sufficiency = cleaned.evidence_sufficiency
    if n_evidence < config.min_evidence:
        sufficiency = "insufficient" if not cleaned.published_evidence else "limited"
    if not cleaned.published_evidence and sufficiency == "sufficient":
        sufficiency = "insufficient"
    return sufficiency


def run(experimental: bool = False) -> dict:
    ev = evidence()
    preds = predictions()
    ctx = context()
    config = PipelineConfig()

    extra_checks = None
    if experimental:
        from src.pipelines.validation_experimental import review_flags

        extra_checks = review_flags

    rows = []
    for fx in fixtures():
        cleaned, summary = validate_report(fx.report, ev, preds)
        kinds = sorted({i.kind for i in summary.issues})
        sufficiency = pipeline_sufficiency(fx.report, cleaned, len(ev), config)
        downgraded = sufficiency != fx.report.evidence_sufficiency
        if downgraded:
            kinds = sorted({*kinds, "pipeline_sufficiency_downgrade"})

        flags: list[str] = []
        if extra_checks is not None:
            flags = sorted({f.kind for f in extra_checks(fx.report, ev, preds, ctx)})

        caught_by = sorted(set(kinds) & set(fx.detecting_kinds)) if fx.detecting_kinds else []
        if fx.expectation == "detect":
            outcome = "detected" if caught_by else "MISSED"
        elif fx.expectation == "clean":
            outcome = "clean" if not kinds else "FALSE POSITIVE"
        else:
            outcome = "undetected as expected" if not kinds else "detected unexpectedly"

        rows.append(
            {
                "fixture": fx.name,
                "modes": list(fx.modes),
                "expectation": fx.expectation,
                "outcome": outcome,
                "issue_kinds": kinds,
                "issues": len(summary.issues),
                "items_dropped": summary.items_dropped,
                "excerpts_checked": summary.excerpts_checked,
                "excerpts_verified": summary.excerpts_verified,
                "declared_sufficiency": fx.report.evidence_sufficiency,
                "pipeline_sufficiency": sufficiency,
                "why": fx.why,
                "notes": fx.notes,
                "tags": list(fx.tags),
                **({"experimental_flags": flags} if extra_checks is not None else {}),
            }
        )

    detected = [r for r in rows if r["expectation"] == "detect"]
    missed = [r for r in rows if r["expectation"] == "miss"]
    controls = [r for r in rows if r["expectation"] == "clean"]
    out = {
        "schema": "perturbevidence.phase5c-benchmark/1",
        "what_this_is": (
            "Synthetic hand-written reports with known defects, run through the production "
            "validation pipeline. No model was called. These results measure the checker, "
            "not any model's scientific reasoning."
        ),
        "mode": "experimental" if experimental else "baseline",
        "prompt_under_test": "research-report-v2 (production default, unchanged)",
        "totals": {
            "fixtures": len(rows),
            "expected_detected": len(detected),
            "actually_detected": sum(1 for r in detected if r["outcome"] == "detected"),
            "expected_missed": len(missed),
            "undetected_as_expected": sum(
                1 for r in missed if r["outcome"] == "undetected as expected"
            ),
            "controls": len(controls),
            "false_positives": sum(1 for r in controls if r["outcome"] == "FALSE POSITIVE"),
        },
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

    print(f"{'fixture':52s} {'expect':8s} outcome")
    for row in result["results"]:
        print(f"{row['fixture']:52s} {row['expectation']:8s} {row['outcome']}")
    print()
    print(json.dumps(result["totals"], indent=2))
    print(f"wrote {PHASE5C / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
