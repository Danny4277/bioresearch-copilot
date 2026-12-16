# Phase 5 recommendations — prioritized

Drawn from the Phase 4 measurements and the two recorded reports. Nothing here is
authorized; each item names what it would change and what evidence supports it.

## Demonstrated, versus hypothesized

Read this before the items. The deficits below are **measured**; the causes are **not**.

| Measured | Hypothesized cause — not isolated |
|---|---|
| The full strategy ranks last of the three full-pool rankers (P@5 0.343 against 0.514 for plain question similarity, 0.457 for BM25), on both the overall and reserved splits. | That the gene-group query expansion is responsible. **Not tested.** No ablation has been run, so the cause could equally be the ranking-text diversity rule, the per-text quota, score aggregation, or an interaction. |
| 318 of 424 pooled papers are from 2026; 6 predate 2023. Date-restricted probes return relevant older work. | That the absent sort parameter causes it. Plausible from the code, **but not demonstrated** — `max_results_per_query`, the query strings themselves, or Europe PMC's default ordering could each contribute. |
| 8 of 14 questions have no `direct` paper among their judged candidates. | That `k = 12` is the binding constraint. **Not tested** — the unjudged remainder of the pool was never examined. |
| None of the four v2 evidence items gives direct support for the specific prediction; two cite papers that do not establish even their general claim. | That a prompt instruction would fix it. **Untested**, and prompt changes are not authorized. |

No item below is a diagnosis. Each names an experiment that would isolate a cause.

**One caveat governs the whole list.** The reserved question split is spent — all 14
questions have now been examined, so none of them can serve as a held-out test of a
retrieval change. Any item below that touches retrieval needs **new questions, written
before the change is made**, or its result is not a measurement. This is the first thing
Phase 5 has to do, and it is cheap: the frozen 424-paper pool supports new questions
without new fetching.

## Retrieval

**R1 — Isolate why the full strategy underperforms. (Highest value.)**
*Measured:* it ranks **last** of the three full-pool rankers — P@5 0.343 against 0.514 for
plain EmbeddingGemma similarity on the question and 0.457 for BM25. It is beaten by the
embedder it is built on, and the reserved split agrees. That much is solid.

*Not established:* why. Gene-group query expansion is the leading suspect, because
`build_retrieval_plan` mixes gene-group queries into the plan so that papers can be
retrieved for genes rather than for the question — but **no ablation has been run**, and the
diversity rule that gives each ranking text its first unclaimed paper is an equally good
candidate. Calling expansion "the cause" would be a hypothesis wearing a result's clothes.

*The experiment:* ablate one component at a time against the frozen pool — question-only
retrieval, expansion without the diversity rule, diversity without expansion — on new
questions, and report each separately. The likely outcome is that some machinery should be
removed, which makes this cheap to act on once the cause is known.

**R2 — Fix the recency skew.** *Measured:* 318 of 424 pooled papers are from 2026 and only
6 predate 2023, while date-restricted probes show relevant older work is reachable — a
1990-restricted MYC / K562 / differentiation query returns results, and a 1985–2005 window
surfaces directly on-topic papers (a 2004 cyclin D1 / STI571 erythroid differentiation
study, a 2005 CTCF study). The pool is not reflecting the literature.

*Suspected, not shown:* that the missing sort parameter is responsible.
`europe_pmc.search` passes none, so Europe PMC's default ordering decides and the client
stops at `max_results_per_query` — plausible from the code, but the query strings and the
per-query cap could contribute independently. Test by re-running the same queries with an
explicit relevance sort and comparing the year distribution before changing the default.

**R3 — Revisit `k = 12`.** *Measured:* eight of fourteen questions have no `direct` paper
among their judged candidates. *Unknown:* whether the pool holds one deeper down — the 392
unjudged papers were never examined, so this cannot yet be called a cut-off problem. Judge
deeper into the pool for a few questions first; only then is a `k` change measurable.

## Interpretation and prompt

**I1 — Make the general-versus-specific distinction explicit in the prompt.** *Measured:*
this failure is present in both recorded reports and survived the v1-to-v2 change.
*Hypothesized:* that an explicit prompt instruction would reduce it. Untested, and prompt v2
is frozen. Across the v2 report's four
evidence groups, **none** gives direct support for the MYC/K562 prediction, and two cite
papers that do not establish even the general mechanism they are attached to: one depletes
CDK8 rather than MYC, the other merely asserts that ribosome biogenesis is "known to be
driven by MYC signalling". A prompt change would require the model to state the cell line
and perturbation of each cited study and to label an item `contextual` whenever either
differs from K562 / MYC loss of function. The repository's rubric now encodes exactly this
test, so the criterion is written down before the prompt is touched.

**I2 — Require the hedge to match the citation's own hedge.** The v2 report grouped an
overexpression study under `supports` for a claim that MYC "imposes a block" on
differentiation, while quoting that study calling the block "transient and reversible" and
"insufficient for leukemogenesis". The model quoted the qualification and labelled past it.
Cheap mitigation: require that when quoted text contains a qualifier, the claim repeat it.

**I3 — Make abstention testable before optimizing it.** Abstention is the behaviour we most
need and least know about: both recorded reports answer the same question, so the offline
audit cannot reach it, and on Q01 the system did not abstain where it should have. The
four-report pilot is designed to probe it. **Do not tune abstention before measuring it** —
there is currently no baseline to improve on.

## Evaluation infrastructure

**E1 — Get human annotation before any further self-evaluation.** Every label in Phase 4 is
LLM-written and provisional. The sheets are ready: 484 relevance rows, a 110-row stratified
pilot, 13 claims across both prompt versions. Until a second annotator exists, no agreement
statistic can be computed and no classification metric is meaningful.

**E2 — Write the new questions now, under seal.** See the caveat at the top. Draft and
freeze them before any retrieval change, with their rationale recorded, so the next
comparison is a test rather than a demonstration.

**E3 — Treat Track A's agreement figure as a ceiling, not a score.** The prediction repeats
CellGemma's own clipped baseline-minus-control vector on 412 of 437 genes; its entire
advantage is 6 genes of genuine disagreement plus 5 where the baseline declines to answer.
Against the residual it scores 0.744 where a constant all-negative prediction scores 0.568.
Any future "improvement" to the decoder must be measured against that 0.568 floor and the
baseline's own 0.718, not against 0.5. And none of it is independent validation: K562 MYC
CRISPRi is in the training family.
