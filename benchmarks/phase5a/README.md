# Phase 5A retrieval experiments

Findings: [`docs/phase5a/findings.md`](../../docs/phase5a/findings.md).

**Every relevance judgment in this directory is AI-generated and provisional.** No human has
annotated. Blank blinded sheets are in `annotation/`.

| File | What it holds |
|---|---|
| `protocol.md` | Frozen before any ranking was examined: candidates, metrics, selection rule |
| `questions.json` | 22 new questions, 14 development / 8 reserved, with rationale and overlap notes |
| `rubric.md` | Graded relevance, frozen with the protocol |
| `baseline_reproduction.json` | `released_full` against production and against Phase 4 |
| `ablation_development.json`, `ablation_reserved.json` | Rankings only, no grading |
| `metrics_development.json`, `metrics_reserved.json` | Provisional judgments and metrics |
| `grader_sensitivity.json` | Lexical versus semantic grader: the confound, measured |
| `selected_strategy.json` | The locked selection, and why the hybrid was not implemented |
| `acquisition.json` (18 requests), `acquisition_cached.json` (10) | Europe PMC experiment, 28 of 40 |
| `request_accounting.json` | Request totals, failures, distinct papers, cached responses |
| `coverage_limitations.json` | Questions with no directly relevant candidate in the pool |
| `annotation/` | 776 blinded rows, 176-row pilot, no system names or ranks |

## Reproducing

Abstracts are not committed. Rebuild the cache with `scripts/phase4_corpus.py`, then:

```
python scripts/phase5a_reproduce.py --cache <dir>      # the baseline gate, run this first
python scripts/phase5a_ablation.py  --cache <dir> --split development
python scripts/phase5a_metrics.py   --cache <dir> --split development
python scripts/phase5a_grader_check.py --cache <dir>
```

`phase5a_acquisition.py` makes live Europe PMC requests (free, no key) and is capped at 40.
Nothing here makes a Gemini request.

## Status

- Reserved split: **spent**, read once on 2026-12-16.
- Production default: **`released_v0_1_4`, unchanged.** Phase 5A compared complete retrieval
  strategies over a shared source corpus, not ranking algorithms over identical candidate
  sets, so the provisional result does not yet support moving the default.
- `question_context` is implemented as a **selectable experimental strategy**.
- Not implemented: `rrf_hybrid`, which tops the metric but fails the protocol's equal-pool
  precondition.
- All judgments are AI-generated proxies and establish no direct experimental support.
