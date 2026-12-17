# Superseded Phase 5B artifacts (correction C22)

These are the artifacts of the first Phase 5B run, kept unchanged so the correction can be
audited rather than taken on trust.

## What was wrong

Experiment B claimed that all five rankers scored the same 424 candidates. Four of them did.
The fifth, `rrf_hybrid`, fused two rankings that had **already been truncated to depth 20**:

```python
fused = rrf_fuse(semantic_rankings["released_full"], bm_ranking, k=DEPTH)  # both lists len 20
```

A document outside both top-20 lists therefore could not appear in the hybrid's output however
the fusion scored it. The hybrid's effective candidate set was the union of two top-20 lists —
at most 40 of 424 — so the one arm whose purpose was to combine the two signals was the one arm
that did not meet the experiment's equal-pool condition. `scored_candidates: 424` was recorded
beside it from the shared pool's length, not measured on the lists that entered the fusion, so
the record asserted an equality the code did not have.

The reported hybrid latency (≈0.0 ms per question) was also the fusion step alone, which is a
dictionary pass over 40 keys. It omitted the cost of producing both inputs, and so understated
the hybrid by roughly two orders of magnitude.

## What the corrected run does

- Fuses the two **complete** orderings over all 424 documents and truncates only afterwards.
- Asserts set and length equality against the shared pool on the actual lists that enter the
  fusion, per question, for each input.
- Reports `marginal_fusion_seconds` (the fusion step) and `standalone_seconds` (both complete
  rankings plus the fusion) separately.

## Scope of the change

Only `rrf_hybrid` is affected. Experiment A and the four non-hybrid rankers in Experiment B are
recomputed by the same code paths as before and are expected to be unchanged; the diff against
these files is the evidence for that, not an assumption.

The reserved split had already been read when this defect was found. Recomputing it repairs a
defect in an arm that was already reported; it is not a second look used to tune or select
anything. The reserved split remains spent, and no production default change follows from any
of these numbers.
