# Phase 5B — controlled retrieval optimization

Findings: [`docs/phase5b/findings.md`](../../docs/phase5b/findings.md).

**Every relevance judgment here is an AI-generated proxy. No human has annotated.** The phase
stops at blinded annotation materials, in `annotation/`, because the automated labels cannot
settle the question it set out to answer.

| File | What it holds |
|---|---|
| `protocol.md` | Frozen before any ranking: configurations, metrics, selection criteria |
| `questions.json` | 24 new questions, 16 development / 8 reserved, with overlap scores |
| `rubric.md` | Graded relevance; the two axes kept separate |
| `experiments_development.json`, `experiments_reserved.json` | Rankings and timings, no grading |
| `metrics_development.json`, `metrics_reserved.json` | Proxy judgments and metrics |
| `grader_sensitivity_development.json`, `grader_sensitivity_reserved.json` | Lexical vs semantic grader |
| `locked_prediction.json` | Predictions committed before the reserved split, and how they scored |
| `annotation/` | the reviewer package — `INSTRUCTIONS.md` and `pilot.tsv`, and nothing else — plus the prepared 316-pair `full_top5.tsv`, the unblinding keys and the per-scope indexes, none of which go to a reviewer |
| `human_label_analysis_plan.md` | analyst-facing, frozen before any label exists; kept outside `annotation/` so it cannot reach a reviewer's folder by accident |
| `superseded/` | the first run's artifacts, preserved so corrections C22-C23 can be audited |

## Results in one paragraph

Candidate-pool size makes **no difference at all** at the depth production uses: `per_text` 8,
16, 32 and full-corpus scoring score identically on every metric on both splits, and the
earliest divergence is position 13 against a production `k=12`. With pools made exactly equal,
BM25 still leads a keyword grader — so Phase 5A's pool-size explanation is wrong too. But each
grader ranks first whichever ranker shares its similarity function: BM25 tops the lexical
grader and falls to last under the semantic one, while `question_only` scores exactly 1.0
under the semantic grader, which is the same function scoring itself. **No candidate is
selected.** The one claim surviving both graders on both splits is that `released_full` ranks
last and `question_context` beats it.

## Reproducing

Abstracts are not committed. Rebuild the cache with `scripts/phase4_corpus.py`, then:

```
python scripts/phase5b_experiments.py   --cache <dir> --split development
python scripts/phase5b_metrics.py       --cache <dir> --split development
python scripts/phase5b_grader_check.py  --cache <dir> --split development
```

Nothing here makes any network request.

## Status

- Reserved split: **spent**, read once on 2026-12-16.
- Production default: **`released_v0_1_4`, unchanged.** No change proposed.
- Phase 4 and Phase 5A artifacts: unchanged.
