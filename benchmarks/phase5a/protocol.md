# Phase 5A retrieval protocol — frozen before any ranking result was examined

Committed before the first ablation was run. Candidate strategies, metrics, selection rule
and the split assignment are all fixed here, so that nothing downstream can be chosen after
seeing results.

## The two questions, kept apart

**A. Given the same candidate papers, which ranking strategy is best?** Run on the frozen
424-paper Phase 4 corpus. Every strategy sees an identical pool, so differences are
attributable to ranking alone.

**B. Which query configuration acquires the most relevant candidates?** A bounded Europe PMC
experiment, capped at **40 search requests**, run only after A is finished.

These are reported separately and never combined into one number. A ranking result says
nothing about acquisition and vice versa.

**The frozen corpus is not the literature.** It is 424 papers from 21 queries made on one
day under one configuration — that configuration being itself one of the things under
examination. Where a question has no relevant candidate in the pool, that is recorded as a
**coverage limitation**, not as a relevance conclusion about the question.

## Questions

22 new questions in `questions.json`, with rationale, biological context, expected evidence
type and an explicit `overlap_note` against the Phase 4 set. **14 development, 8 reserved.**

The Phase 4 set of 14 is spent: both splits have been examined. It is still used here for
one purpose only — checking that the baseline reproduction returns the numbers Phase 4
recorded — and never for selection.

**Reserved discipline.** The reserved 8 are not examined during ablation or tuning. They are
read **once**, after the candidate is locked, and are spent at that point. No metric,
relevance definition or acceptance criterion may change after they are read.

## Candidate strategies

Fixed now. Each is a ranking over the same pool, differing only in the stated component.

| Id | Strategy | What it changes |
|---|---|---|
| `released_full` | The released PerturbEvidence strategy, unmodified | the baseline under test |
| `question_only` | EmbeddingGemma similarity on the question text alone | no expansion, no diversity, no context |
| `bm25` | BM25 over title + abstract | lexical baseline |
| `context_no_genes` | Question + the context text, no gene-group ranking texts | **A**: removes gene expansion, keeps biological context |
| `expansion_no_diversity` | All released ranking texts, diversity rule disabled | **B**: isolates the diversity rule from expansion |
| `question_limited_diversity` | Question + context only, one diversity pick | **B**: minimal diversity |
| `no_context` | Question + gene texts, context text removed | **C**: isolates the context text |
| `rrf_hybrid` | Reciprocal rank fusion of `bm25` and `question_only` | **D**: lexical + semantic fusion |

Released components, for reference: six ranking texts (`question`, `context`, `neutral:up`,
`contrary:up`, `neutral:down`, `contrary:down`); a diversity rule giving each text its first
unclaimed paper before filling by score; and `best(key) = max` over texts.

RRF uses `1/(60 + rank)`, the standard constant, with equal weights. **No hyperparameter
search**: if equal-weight RRF does not help, that is the result.

**Depth (E).** k = 5, 12, 20 reported for the selected strategy and the three baselines.
Depth is reported, never used to compensate for poor relevance.

## Metrics

**Primary selection metric: nDCG@12** on graded relevance, gains `direct = 2`,
`contextual = 1`, `irrelevant = 0`, discount `1/log2(rank+1)`.

Secondary, all reported per question and in aggregate: Precision@5, Precision@12, pooled
Recall@12, direct evidence retrieved at k, rank of the first directly relevant paper,
foundational-literature coverage (P21 and any pre-2010 relevant paper), biological context
compatibility, candidate-pool coverage, and ranking runtime.

Direct and contextual relevance are **reported separately** as well as combined. Pooled
recall is recall against the judged pool only and is never described as literature recall.

**No significance claim** will be made from 14 development questions. Differences are
reported with per-question spread; the word "significant" is not used without a test that
licenses it.

## Selection rule, fixed in advance

1. Rank candidates by **development nDCG@12**.
2. Among those within **0.02** of the best, choose the **simplest** — fewest ranking texts,
   then no diversity rule, then no fusion. Simplicity breaks near-ties on purpose: a
   complicated strategy that merely matches a simple one is not an improvement.
3. A candidate is disqualified if it reduces **direct evidence retrieved at 12** by more
   than 10% relative to `released_full`, whatever its nDCG. Overall gain bought by losing
   direct evidence is not an improvement for this application.
4. Lock the configuration. Then, once, evaluate it and the three baselines on the reserved 8.
5. If no candidate beats `released_full` on development, **keep the released default and
   report the negative result.** That is an acceptable outcome of this protocol.

## Relevance judgments

Provisional and **AI-generated**, applied by a rubric fixed before ranking (`rubric.md`).
They support development experiments; they are not independent scientific validation, and
every artifact says so.

Each judgment records `direct`, `contextual` or `irrelevant`, plus the two axes carried over
from Phase 4 — whether a paper supports the **general mechanism** and whether it applies to
**this specific prediction** (MYC loss of function in K562). Papers from other cell types are
**not** rejected automatically: they are frequently the best contextual evidence available.

Judgment coverage is reported per question, and **unjudged is never reported as
irrelevant**.

## Reproducibility

Recorded for every run: embedding model id and revision, normalization, deterministic
tie-breaking (by key, ascending, after score), pool checksum, k, ranking texts, and runtime.
Abstracts stay in a local cache outside git; only metadata, identifiers and checksums are
committed.

## What this protocol cannot establish

- Whether better ranking produces better Gemini interpretations. Not tested, and not
  testable while the live pilot is deferred.
- Whether the frozen corpus contains the relevant literature at all. Bounded acquisition (B)
  addresses coverage, not completeness.
- Anything about human agreement. Blank annotation sheets are prepared; no human has
  annotated.
