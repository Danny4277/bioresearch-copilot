# Phase 5C artifacts

Offline interpretation-quality development. No model was called; $0 spent.

| File | What it is |
|---|---|
| `benchmark_baseline.json` | 24 synthetic fixtures through the **production** validation pipeline: 10/10 deterministic defects detected, 11/11 reviewer-only defects undetected, 0 false positives on controls |
| `benchmark_experimental.json` | the same fixtures with the experimental triage flags enabled: 7 of 11 undetected fixtures surfaced as candidates, 0 flags on controls |
| `live_protocol.md` | the frozen, **unexecuted** protocol for comparing prompt v2 against v3-experimental |

The fixtures are in `scripts/phase5c_fixtures.py` and the runner in
`scripts/phase5c_benchmark.py`. The taxonomy they are keyed to is
`docs/phase5c/taxonomy.md`; the write-up is `docs/phase5c/findings.md`.

**These are engineering fixtures.** Every abstract was written for the fixture file, no paper
is real, and no result here says anything about any model's scientific reasoning or about any
gene. A report assembled by hand cannot evidence what a model would write.
