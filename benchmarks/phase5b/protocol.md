# Phase 5B protocol — frozen before any ranking was examined

Committed before Experiment A or B was run. Questions, rubric, metrics, configurations and
selection criteria are all fixed here. Nothing below was changed after seeing a result; any
correction is recorded as such rather than edited away.

## What Phase 5A could not answer, and why this exists

Phase 5A compared **complete retrieval strategies over a shared source corpus**. It could not
compare **ranking algorithms over identical candidate sets**, because `per_text=8` ties
candidate-pool size to the number of ranking texts: `released_full` reached 17–20 papers,
`context_no_genes` 11–16, `question_only` exactly 8, while BM25 and the hybrid ranked all 424.
65% of BM25's top-12 was unreachable by any embedding strategy.

Phase 5B separates the two deliberately:

- **Experiment A** varies candidate generation with the ranking algorithm held fixed.
- **Experiment B** varies the ranking algorithm with the candidate set held identical.

Neither experiment alone licenses a production change, and this protocol does not authorize
one: §7 of the authorization forbids moving the default on provisional automated labels.

## Questions

24 new questions, `questions.json`: **16 development, 8 reserved.** Evidence types:
7 supporting, 5 contrasting, 8 contextual, 4 insufficient.

Overlap was checked by exact match and Jaccard token overlap against all 36 previously used
questions (14 Phase 4, 22 Phase 5A). Maximum overlap 0.429; no exact duplicates. One draft
scored 0.857 against Phase 4 Q03 and was **replaced before freezing**, recorded in
`questions.json` under `rejected_during_drafting`.

The Phase 4 and Phase 5A reserved questions are **spent** and are not reused for selection.

## Graded relevance

As Phase 5A, with the two axes kept separate:

| Label | Gain | Meaning |
|---|---|---|
| `direct` | 2.0 | Reports experimental evidence that answers the question as asked |
| `contextual` | 1.0 | Relevant mechanism or background, but not evidence for this specific claim |
| `irrelevant` | 0.0 | Neither |

**Topical relevance and experimental directness are recorded separately** and never collapsed
into one score. A paper may be topically on-point and experimentally indirect; that is a
common and informative combination, not a scoring problem.

Unjudged is **not** irrelevant. Judgment coverage is reported per question.

## Experiment A — candidate-pool sensitivity

Ranking algorithm fixed at the released strategy's ranking texts. Only candidate generation
varies:

| Configuration | `per_text` | Expected pool |
|---|---|---|
| `per_text_8` | 8 | the released baseline |
| `per_text_16` | 16 | |
| `per_text_32` | 32 | |
| `full_corpus` | all 424 | no narrowing at all |

Measured: actual candidate-pool size, candidate coverage against the judged pool, nDCG@5,
nDCG@12, P@5, P@12, pooled recall, direct-evidence coverage, wall-clock runtime and peak
memory. All other parameters held fixed.

**The question this answers:** how much of Phase 5A's measured effect was candidate
acquisition rather than ranking. An improvement that appears here and not in Experiment B is
an acquisition effect, and vice versa.

## Experiment B — equal-pool ranking

Every ranker scores **the same candidate IDs over the same source documents**, and returns
the same requested depth wherever the pool permits. Pre-registered rankers:

1. `question_only` — question text alone, semantic
2. `question_context` — question plus biological context, semantic
3. `released_full` — the released six ranking texts, semantic
4. `bm25` — lexical
5. `rrf_hybrid` — equal-weight reciprocal rank fusion of `released_full` and `bm25`, `k=60`

RRF `k=60` is fixed here, before any result is seen, and is not tuned.

**The shared pool** is the union of every ranker's reachable candidates under full-corpus
scoring, so no ranker is handicapped by a narrowing another ranker escapes. Where a ranker
cannot fill the requested depth, the shortfall is reported rather than padded.

Measured: nDCG@5, nDCG@12, P@5, P@12, recall against the judged pool, direct-evidence
coverage, ranking latency, memory and computational overhead. Per question and aggregate.

Pooled recall is **not** exhaustive corpus recall and is never described as such.

## Metrics

Primary for comparison: **nDCG@12**. Secondary: nDCG@5, P@5, P@12, pooled recall@12,
direct-evidence count at 12, rank of the first directly relevant paper, candidate-pool
coverage, latency, memory.

Direct and contextual relevance are reported separately throughout.

## Selection criteria

Fixed here, before any ranking was examined:

1. Rank configurations by development-split nDCG@12.
2. Among configurations within **0.02** of the best, prefer the simplest and cheapest.
3. Disqualify any configuration whose direct-evidence count at 12 falls more than **10%**
   below `released_full`.
4. Lock the choice before the reserved split is read.
5. Read the reserved split **once**, then mark it spent.

**No production default change may follow from this evaluation.** The authorization forbids
it on provisional automated labels, and the judgments here are automated. The outcome of
selection is a *recommendation with its evidence*, to be decided after independent human
annotation.

## Judgments

The relevance labels used for Experiments A and B are **AI-generated proxies**: a
pre-registered keyword rule, with a semantic re-grade as a sensitivity check, exactly as in
Phase 5A where the two graders disagreed enough to move BM25 three ranks.

They support development experiments. They do **not** constitute independent validation, and
no result in this phase is described as human-validated. Blinded materials for independent
human annotation are prepared under §6 and the phase stops there for annotation.

## Statistics

24 questions is too few for a claim of statistical significance, and none is made. Results
are reported per question and in aggregate, with failure examples.

## Cost

$0. No Gemini request, no model-discovery request, no new Europe PMC request. Experiments run
entirely over the frozen 424-paper corpus already cached locally.
