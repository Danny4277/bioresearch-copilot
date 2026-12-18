# Phase 5C artifacts

Offline interpretation-quality development. No model was called; $0 spent.

| File | What it is |
|---|---|
| `benchmark_baseline.json` | 24 synthetic fixtures driven through the real `run_research`: **10 of 11** deterministic fixtures detected, **4 of 4** reviewer-only fixtures undetected, **3 of 3** controls clean, 0 false positives |
| `benchmark_experimental.json` | the same fixtures with experimental triage enabled: **6 of 6** surface fixtures flagged, plus the one missed deterministic fixture; 0 flags on reviewer-only fixtures, 0 on controls |
| `live_protocol.md` | the frozen **design** for comparing v2 against v3-experimental — pending question selection, reviewer recruitment, budget authorization and a shared-evidence harness that does not exist |
| `superseded/` | the first run's artifacts and what was wrong with them |

Fixture counts are not taxonomy counts: 24 fixtures here, 30 sub-modes in
`docs/phase5c/taxonomy.md`. Each fixture is one instance of a sub-mode, not coverage of it.

The fixtures are in `scripts/phase5c_fixtures.py` and the runner in
`scripts/phase5c_benchmark.py`. The taxonomy they are keyed to is
`docs/phase5c/taxonomy.md`; the write-up is `docs/phase5c/findings.md`.

**These are engineering fixtures.** Every abstract was written for the fixture file, no paper
is real, and no result here says anything about any model's scientific reasoning or about any
gene. A report assembled by hand cannot evidence what a model would write.
