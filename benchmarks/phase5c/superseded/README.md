# Superseded Phase 5C benchmark artifacts

The first Phase 5C run, kept so the correction can be audited.

## What changed, and why

**1. The headline mis-grouped a deterministic failure as an expected miss.** The first run
sorted fixtures by what the checker was *expected* to do rather than by the taxonomy's
verdict, so `f04c_invented_decoded_lfc_value` — a sub-mode the taxonomy calls
**deterministic** — was counted under "reviewer-only defects undetected". That produced the
headline "10 of 10 detected, 11 of 11 undetected as predicted", which read as a clean sweep
and hid the one deterministic defect the checker does not look for.

Corrected grouping, by taxonomy verdict:

| | First run's framing | Corrected |
|---|---|---|
| Deterministic fixtures detected | "10 of 10" | **10 of 11** |
| Surface fixtures flagged by triage | counted with reviewer-only | **6 of 6** |
| Reviewer-only fixtures undetected | "11 of 11" | **4 of 4** |
| Controls clean | 3 of 3 | 3 of 3 |

The corrected table also separates fixture counts from taxonomy counts: 24 fixtures here,
30 sub-modes in the taxonomy. The fixtures are instances, not coverage.

**2. The benchmark did not run the pipeline it claimed to measure.** The first version
called `validate_report` directly and **reimplemented** `run_research`'s sufficiency rules in
a local `pipeline_sufficiency` function, guarded by a test that compared source strings. A
source-string test notices a reformatting and misses a behaviour change. The benchmark now
drives `research_pipeline.run_research` itself with a mock provider and a vector store of the
fixture abstracts, so retrieval, prompt construction, generation handling, validation and the
sufficiency rules all run as in production and cannot drift.

**3. A chained-substitution bug, found by that change.** Driving the real pipeline means
retrieval assigns the evidence ids, so each fixture's ids are remapped onto them. The first
remapper substituted one id at a time, which chains: `E1→E2` followed by `E2→E3` turns an
original `E1` into `E3`. This silently repaired `f07d` (the wrong-paper quote started
matching) and broke `f01c` (its correct quote stopped matching), producing two wrong outcomes
in an intermediate run. Fixed with a single callback pass. The bug never reached a published
artifact; it is recorded because it is exactly the kind of error the rewrite was meant to
expose.

**4. The numeric triage rule flagged identifiers as quantities.** `review_number_not_in_any_source`
fired on any number absent from the sources, so it flagged the PMID/PMCID/DOI fixture — a
citation defect, not a quantitative one. It is now
`review_quantity_not_in_any_source` and fires only on a number carrying a quantity cue (a
unit, a statistic, a count of something measured), with prediction ranks and the control cell
index exempt. Evidence ids, identifiers, years and digit-bearing gene symbols are out of
scope by construction rather than by exception. The experimental v3 prompt's rule 9 was
reworded to draw the same line.

Prompt v2 is untouched by all of this; its frozen hash is unchanged.
