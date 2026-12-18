# Phase 5B — controlled retrieval optimization

Protocol, questions, rubric, configurations and selection criteria were frozen and committed
before any ranking was examined. Every relevance judgment here is an **AI-generated proxy**;
no human has annotated.

**Headline: two of my own Phase 5A hypotheses are falsified, and no retrieval strategy is
selected.** The production default is unchanged and no change is proposed.

---

## Experiment A — the candidate bottleneck is not a bottleneck

Candidate generation varied; ranking algorithm held fixed.

| Configuration | Candidate pool | nDCG@5 | nDCG@12 | P@5 | P@12 | direct@12 |
|---|---|---|---|---|---|---|
| `per_text_8` (released) | 17–24, mean 21.5 | 0.5732 | 0.6400 | 0.6375 | 0.6875 | 11 |
| `per_text_16` | 35–49, mean 42.3 | 0.5732 | 0.6400 | 0.6375 | 0.6875 | 11 |
| `per_text_32` | 72–98, mean 85.0 | 0.5732 | 0.6400 | 0.6375 | 0.6875 | 11 |
| `full_corpus` | 424 | 0.5732 | 0.6400 | 0.6375 | 0.6875 | 11 |

*(development split, 16 questions; reserved split identical in kind: all four at nDCG@12
0.6109, direct@12 7)*

**Not merely similar — identical, on every metric, on both splits.** The candidate pool grows
twentyfold and the output does not move by one position.

The mechanism is simple once measured. The earliest position at which any configuration
diverges from `per_text=8` is **position 13**, across all 16 development questions. Production
uses **k=12**. The narrowing discards only papers that would have ranked below the cut anyway,
because a paper absent from every ranking text's top 8 cannot have a high enough best-score to
reach the top 12.

**This falsifies my own Phase 5A conclusion.** That write-up called `per_text=8` "the finding
that mattered most," said 95% of the corpus is "discarded before ranking begins," and
recommended testing it first. The discarding is real; the consequence I attributed to it is
not. At k=12 there is none.

What is true, and bounded: the margin is **exactly one position**. Raising `k` above 12 would
make `per_text` bite immediately. It is a sufficient optimization, not a comfortable one.

Cost of removing it: ~1 ms per question (115 ms versus 117 ms). Nothing is bought for it.

## Experiment B — equal pools, and the hypothesis fails again

All five rankers scored **the same 424 documents** and returned 20 of 20, asserted per
question rather than assumed.

**This section was corrected after the first Phase 5B run.** In that run four rankers met the
equal-pool condition and the fifth did not: `rrf_hybrid` fused two rankings that had already
been truncated to depth 20, so the one arm whose purpose was to combine both signals drew from
the union of two top-20 lists rather than the shared pool, while the artifact recorded 424
candidates beside it from the pool's length. The hybrid now fuses two **complete** orderings
over all 424 documents and truncates afterwards, with set and length equality asserted on the
lists that enter the fusion. Only `rrf_hybrid` changed; Experiment A and the other four
rankers reproduce identically, which the diff against `benchmarks/phase5b/superseded/` shows.
Details in `benchmarks/phase4/corrections.md` (C22).

Development split (16 questions):

| Ranker | nDCG@5 | nDCG@12 | P@5 | P@12 | direct@12 | ms/question |
|---|---|---|---|---|---|---|
| `bm25` | 0.8161 | 0.8383 | 0.9375 | 0.8958 | 34 | 1.5 |
| `rrf_hybrid` | 0.7889 | 0.8299 | 0.9250 | 0.9063 | 35 | 0.1 (121.5 standalone) |
| `question_only` | 0.7466 | 0.7716 | 0.9125 | 0.8698 | 26 | 18.9 |
| `question_context` | 0.5460 | 0.5982 | 0.6875 | 0.7135 | 15 | 36.8 |
| `released_full` | 0.5147 | 0.5681 | 0.6375 | 0.6875 | 11 | 119.9 |

The hybrid carries two latency figures because one number cannot describe it honestly. The
fusion step itself is 0.1 ms — a dictionary pass over two rank lists. Producing the two
rankings it fuses costs 121.5 ms, which is what running the hybrid actually costs. Reporting
only the fusion step, as the first run of this experiment did, understates it a thousandfold.

Reserved split (8 questions, read once):

| Ranker | nDCG@5 | nDCG@12 | P@5 | P@12 | direct@12 |
|---|---|---|---|---|---|
| `rrf_hybrid` | 0.8724 | 0.8817 | 0.9750 | 0.9167 | 13 |
| `question_only` | 0.8114 | 0.8486 | 0.9250 | 0.8958 | 12 |
| `bm25` | 0.8224 | 0.8322 | 0.9500 | 0.9063 | 13 |
| `question_context` | 0.5173 | 0.6362 | 0.6250 | 0.7292 | 9 |
| `released_full` | 0.4892 | 0.5769 | 0.6000 | 0.6563 | 7 |

Phase 5A suspected BM25's advantage came from its larger pool. **With pools now exactly equal,
BM25 still leads the lexical grader.** That hypothesis is withdrawn too.

## The grader decides the winner, and that is the result

The pre-registered grader is lexical and BM25 is lexical. Re-grading semantically at matched
label proportions:

| Ranker | Lexical nDCG@12 | Semantic nDCG@12 | Rank movement |
|---|---|---|---|
| `bm25` | 0.8383 | 0.6752 | **1st → 5th (+4)** |
| `rrf_hybrid` | 0.8299 | 0.8687 | 2nd → 2nd (0) |
| `question_only` | 0.7716 | **1.0000** | 3rd → 1st |
| `question_context` | 0.5982 | 0.7305 | 4th → 3rd |
| `released_full` | 0.5681 | 0.6875 | 5th → 4th |

Reserved split, the same check: `rrf_hybrid` 0.8817 → 0.9022 (1st → 2nd), `question_only`
0.8486 → **1.0000** (2nd → 1st), `bm25` 0.8322 → 0.7286 (3rd → 4th), `question_context`
0.6362 → 0.7317, `released_full` 0.5769 → 0.6685 (5th → 5th).

The pattern is sharper than a disagreement about magnitudes. **Each grader ranks first
whichever ranker shares its similarity function.**

- The lexical grader matches keywords; BM25 ranks by keyword matching. It wins on the
  development split, and on the reserved split the two keyword-based entries — the hybrid and
  BM25 — take 1st and 3rd around `question_only`.
- The semantic grader compares question and document embeddings; `question_only` ranks by
  question–document embedding similarity. It scores **exactly 1.0** — the same function
  scoring itself.

Neither number is evidence about retrieval quality. Both are circular, symmetrically.

**So no candidate is selected.** The pre-registered selection rule is reported as inapplicable
rather than applied to numbers that cannot bear it. That is the finding of this phase, not an
obstacle to it: *with automated proxy judgments, the grader chooses the winner.*

## What survives both graders, on both splits

One ordering claim: **`released_full` is last under the lexical grader and 4th of 5 under the
semantic one, on both splits, and `question_context` beats it under both.** The released
strategy's six ranking texts are not an advantage. This agrees with Phase 5A.

It is also the most expensive at 118 ms/question against BM25's 1.5 ms.

That is a claim about ordering, not a licence to change the default.

A second claim survives both graders once the hybrid is fused correctly: **`rrf_hybrid` is the
least grader-sensitive of the five.** It moves 0 ranks between graders on the development split
and 1 on the reserved split, where BM25 moves 4 and `question_only` is scored 1.0 by the
function it ranks by. It is also the only ranker in the top two under both graders on both
splits.

That is a statement about *stability*, and it is the most interesting thing the corrected run
produced. It is still not a selection. A ranker that neither circular grader can flatter is a
ranker worth putting in front of a human reader first — a hypothesis for the annotation review
to test, written down here so it can fail there. It buys that stability at 121.5 ms per
question against BM25's 1.5 ms, because it has to compute both inputs.

## Locked predictions, and the one that missed

Four predictions were committed before the reserved split was read:

| Prediction | Verdict |
|---|---|
| Experiment A identical at k=12 | **Confirmed** |
| `released_full` last under the lexical grader | **Confirmed** |
| BM25 leads lexically, then falls semantically | **Partial miss** |
| `question_only` at ≈1.0 semantically | **Confirmed** (exactly 1.0) |

**The miss, stated plainly:** BM25 did *not* lead the lexical grader on the reserved split. It
came **3rd** of 5 there, behind `rrf_hybrid` (0.8817) and `question_only` (0.8486) at 0.8322.
The second half held: BM25 still fell under the semantic grader. The specific claim that BM25
always wins under a lexical grader is falsified by my own reserved split, and the correction to
the hybrid made the miss larger rather than smaller. It does not change the conclusion, which was already that no selection
is defensible, but it is recorded as a miss rather than smoothed over.

## Negative and conflicting results

- `per_text` makes **no** difference at k=12. Negative, on both splits.
- Larger candidate pools bought **nothing**. Negative.
- Phase 5A's pool-size explanation for BM25 is **wrong**. Negative.
- Phase 5A's framing of `per_text` as the dominant effect is **wrong**. Negative.
- The two graders **conflict** about the winner, and the lexical winner itself changed
  between splits.
- **A finding of this phase was itself an artifact.** The first run concluded that fusion did
  not help — that `rrf_hybrid` was worse than BM25 lexically and worse than `question_only`
  semantically. That conclusion came from fusing two truncated lists. Corrected, fusion helps:
  the hybrid is 2nd of 5 lexically and 2nd semantically on the development split, and 1st
  lexically on the reserved split. The withdrawn conclusion is the clearest evidence in this
  phase that an equal-pool claim has to be asserted on the data that enters each ranker, not
  recorded beside it.

## Measured versus hypothesized

| Measured | Hypothesized |
|---|---|
| All four `per_text` configurations score identically at k=12 | That `per_text` throttles retrieval quality — **falsified** |
| Divergence begins at position 13 | That raising `k` would be safe — untested |
| BM25 leads the lexical grader with equal pools | That its advantage came from pool size — **falsified** |
| BM25 falls to last under the semantic grader | That its advantage is a grader artifact — supported, not proven |
| `question_only` scores exactly 1.0 semantically | That it is genuinely best — **circular, not supported** |
| `released_full` last under both graders, both splits | That its extra ranking texts help — **falsified** |
| `rrf_hybrid` moves 0–1 ranks between graders, versus BM25's 4 | That it is therefore the best ranker — **not supported**; low grader sensitivity is not evidence of relevance |
| The first run's "fusion did not help" came from truncated fusion inputs | — **withdrawn**, measured wrong |

## Judgment coverage

Judged pools are the union of every configuration's results per question; everything else in
the 424-paper corpus is **unjudged, which is not irrelevant**. Coverage is recorded per
section in `metrics_*.json`. Pooled recall is recall against the judged pool and is **never**
exhaustive corpus recall.

## Performance

Pool embedding dominates everything: ~17 s for 424 documents, ~1.1 GB peak. BM25 index
construction and querying are negligible (1.5 ms/question) and RRF fusion is arithmetic on two
rank lists. Per-configuration timings are in `experiments_*.json`.

## No significance claimed

16 development and 8 reserved questions. No statistical test was run and the word
"significant" is not used.

## What this does not show

- **Which strategy actually retrieves better evidence.** The automated labels cannot say, and
  this is the central open question. The 144-pair pilot is what goes out for annotation: a
  feasibility study covering 45–50% of each ranker's top five, which **cannot** support a
  comparative claim. The 316-pair sheet that covers 100% of it is prepared and reproducible but
  is not being distributed. The analysis procedure is frozen in
  `benchmarks/phase5b/human_label_analysis_plan.md`, with a dated pre-annotation clarification
  covering missing judgments, insufficient-information rows, multi-reviewer aggregation and
  tied agreement scores. The two sheets' row identifiers are **not interchangeable**: both
  number from A0001 and no shared id means the same pair, so labels transfer by
  `(question_id, paper_key)` only. **No human has annotated.**
- That improved retrieval would improve the Gemini-generated scientific interpretation.
  Untested; the live pilot remains deferred.
- That the frozen 424-paper corpus represents the literature. It does not.
- Anything licensing a production default change. None is proposed, and the authorization
  forbids one on these labels — a rule this phase shows to be well founded.
