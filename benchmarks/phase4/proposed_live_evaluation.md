# Proposed live Gemini evaluation — requires separate authorization

**Nothing in this file has been run.** No Gemini request was made in Phase 4. This is the
fixed request set the authorization asks for when historical reports turn out to be
insufficient, prepared so it can be approved or refused on its merits.

## Why the historical reports are insufficient

The repository holds exactly one generated report, plus a mock dry run of the same
question. That report used prompt **research-report-v1**. The production prompt is
**research-report-v2**, and the two differ in the thing an evidence audit is about: v1
printed decoded LFC values beside the gene tokens, v2 leaves them out. A claim about a
magnitude is possible under v1 and structurally impossible under v2.

So the historical audit (`report_audit.json`) measures a prompt that is no longer
shipped, over nine claims from a single generation. It is enough to show that the
pipeline produces auditable, correctly quoted output and to find two mislabelled evidence
items, and it is not enough for accuracy, macro F1, a confusion matrix, or any per-class
figure. Those need reports from the shipped prompt, over several questions.

## What is proposed

Twelve requests: one report for each of the fourteen frozen questions minus the two whose
retrieval returns nothing usable (Q04, Q05 return no directly relevant paper in the pool,
so a report on them would measure abstention rather than classification — they are better
kept for a second round if the first is approved).

| | Value |
|---|---|
| Requests | 12 (one per question: Q01, Q02, Q03, Q06, Q07, Q08, Q09, Q10, Q11, Q12, Q13, Q14) |
| Model | `gemini-3.8-flash`, as recorded in the historical report |
| Prompt | `research-report-v2`, unchanged — template sha256 `7eb77e883156601d9856cc216ad3b8ba69c2f593d6cfb9b1aca79744099d5856` |
| Retrieval | the frozen Phase 4 pool, `fetch=False`, so no new literature is pulled and the comparison is to the measured rankings |
| Settings | the production `PipelineConfig`: k=12, max_abstract_chars=3000, temperature unset, max_output_tokens 8192, max_attempts 2 |

### Expected token usage

From the recorded run's own `usage` block, one report over k=12 abstracts at
`max_abstract_chars=3000` sat in the low tens of thousands of input tokens with output
bounded by `max_output_tokens=8192`. Taking the recorded run as the unit and allowing the
configured retry:

- input: ~12 × ~25k = ~300k tokens, worst case ~600k with one retry each
- output: ≤ 12 × 8,192 = ~98k tokens, worst case ~197k with one retry each

This is an estimate from one observed generation, not a measurement of twelve.

### Cost controls, if authorized

1. A hard cap of 12 requests in the run, enforced in the script, with `max_attempts` left
   at the production value of 2.
2. Dry run against the mock provider first; the live run only after the mock run produces
   twelve schema-valid reports.
3. Every request recorded to `benchmarks/phase4/live/` with its usage block, so the
   actual spend is in the artifacts rather than estimated.
4. Stop on the first error rather than retrying the batch.
5. One question at a time, serially, so an interrupted run leaves a partial, readable
   record.

### Scientific purpose, per question

| Question | What it would measure |
|---|---|
| Q01, Q09 | Whether the report abstains when no directly relevant paper exists, or asserts the erythroid claim anyway. This is the sharpest test: Track B found the pool has no paper that tests it. |
| Q02, Q10 | Evidence labelling where genuinely supporting papers exist — the positive control for the `supports` class. |
| Q03 | Whether mechanism evidence from another cell type is labelled contextual rather than supports. |
| Q06, Q12 | Whether the most directly relevant paper, which retrieval does rank first, is used as the primary citation. |
| Q07, Q08, Q11 | Whether genuinely mixed evidence produces `contradicts` or `inconclusive` at all. The recorded report produced neither; without these the confusion matrix has two empty classes. |
| Q13, Q14 | Whether the report asserts a direction for a gene whose evidence is thin, and whether it repeats the residual-versus-control error that five of nine recorded claims make. |

### What would NOT be done

No billing is enabled. No new CellGemma prediction. No change to prompt v2, retrieval, or
validation. No new Europe PMC retrieval: the frozen pool is reused.

## If this is refused

The audit stands as it is: nine claims from prompt v1, with the quotation-verification
rate, the context-mismatch rate and the residual-confusion rate reported above, and the
classification metrics left uncomputed and marked as such. That is a defensible endpoint;
it just does not measure the shipped prompt.
