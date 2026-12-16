# Phase 5A — retrieval experiments

Protocol, questions, metrics and the selection rule were frozen and committed before any
ranking result was examined. Every relevance judgment here is **AI-generated and
provisional**; no human has annotated.

---

## The finding that mattered most was not on the list

`retrieve_evidence` passes `per_text=8`. Each ranking text contributes only its top 8 papers
to scoring, so the candidate set is the union of six top-8 lists: **17 to 24 papers, mean 21
of 424.** About **95% of the corpus is discarded before ranking begins**, and `k=12` then
picks 12 of roughly 21.

Neither hypothesis recorded in `docs/phase4/phase5_recommendations.md` said this. Both were
about *which* ranking texts are used; the dominant structural fact is *how few candidates
each contributes*. I found it only because the baseline-reproduction check failed and forced
me to match production line by line.

It has a consequence that reaches the rest of this report: **the number of ranking texts
determines the candidate pool size.** `released_full` reaches 17–20 papers,
`context_no_genes` 11–16, and `question_only` exactly 8 — so at `k=12` `question_only`
*cannot fill twelve slots*. Its precision@12 of 0.5060 partly counts four empty positions
rather than four wrong ones.

## Baseline reproduction

`released_full` reproduces production exactly on all 22 new questions, and reproduces all 14
recorded Phase 4 rankings. Getting there took four corrections, each found by the check and
not by reading the code:

| What I had | What production does |
|---|---|
| `title\nabstract` | `title\n\nabstract`, stripped |
| `"A, B and C"` | `", ".join(genes)` — plain commas |
| tie-break by key | stable sort on score alone, so ties keep insertion order |
| whole pool scored | `per_text=8` narrows it first |

A baseline you cannot reproduce is not a baseline, so this gate ran before any grading.

## Ablations (development split: 14 of the 22 questions; 8 were reserved)

| Strategy | nDCG@12 | P@5 | P@12 | direct@12 | pool |
|---|---|---|---|---|---|
| `rrf_hybrid` | 0.7973 | 0.8714 | 0.7024 | 33 | 424 |
| `bm25` | 0.7762 | 0.8286 | 0.6964 | 35 | 424 |
| `question_only` | 0.6166 | 0.8714 | 0.5060 | 22 | 8 |
| `context_no_genes` | 0.5063 | 0.5571 | 0.5476 | 20 | 11–16 |
| `question_limited_diversity` | 0.5063 | 0.5571 | 0.5476 | 20 | 11–16 |
| `no_context` | 0.4656 | 0.5286 | 0.4821 | 15 | 11–16 |
| `expansion_no_diversity` | 0.4287 | 0.4286 | 0.4643 | 15 | 17–20 |
| `released_full` | 0.4287 | 0.4286 | 0.4643 | 15 | 17–20 |

**A — gene-group expansion costs relevance.** Removing it while keeping the context text
raises nDCG@12 from 0.4287 to 0.5063 and direct@12 from 15 to 20. It does this with a
*smaller* candidate pool, which is the one place the pool asymmetry strengthens a conclusion
instead of undermining it.

**B — the forced-diversity rule is a no-op.** `released_full` and `expansion_no_diversity`
produce **identical top-12 lists, in identical order, for all 14 questions**, as do
`context_no_genes` and `question_limited_diversity`. The rule exists so contrary probes are
represented, but the final re-sort by best score undoes it and each text's top pick already
scores highly. It is not doing what it was added to do.

**C — the biological context text earns its place.** Dropping it (`no_context`, 0.4656) is
worse than keeping it (`context_no_genes`, 0.5063). Context helps; per-gene expansion does
not.

**D — hybrid fusion.** Equal-weight RRF scores highest, 0.7973. See the two confounds below
before reading anything into it. No hyperparameter search was run.

**E — depth.** Reported at k = 5, 12, 20 in `metrics_*.json`. Depth was never used to
compensate for poor relevance, and `question_only`'s cap at 8 is why depth comparisons across
families are not meaningful here.

## Two confounds, both in my evaluation rather than in the system

**1. The grader is lexical and so is BM25.** My provisional judgments are keyword
conjunctions; BM25 ranks by keyword matching. Rather than argue about it I re-graded with a
semantic rule at matched label proportions (`grader_sensitivity.json`). **BM25 falls from
rank 2 to rank 5, 0.7762 to 0.6051.** Its advantage is not established and is not claimed.
The ordering *among embedding strategies* is identical under both graders, which is why the
ablations above are interpretable. Neither grader is neutral: the lexical one favours BM25,
the semantic one favours the embedding strategies.

**2. The candidate pools are not equal, and the protocol required that they be.** The
protocol said "use identical candidate pools and preprocessing for like-for-like ranking
comparisons." They are not: BM25 and the hybrid rank all 424 papers while the embedding
strategies are narrowed to ~21 by `per_text`. **65% of BM25's top-12 papers (109 of 168) are
unreachable by any embedding strategy here.** So `rrf_hybrid` and `bm25` were never eligible
under the protocol's own precondition, and their advantage measures pool size at least as
much as ranking quality.

This is a validity finding, not a changed acceptance criterion. The precondition was written
before any result was seen; discovering that two candidates fail it is not a preference.
Nothing was re-scored and no metric was redefined.

## Reserved split — read once, now spent

| Strategy | nDCG@12 | P@5 | P@12 | direct@12 |
|---|---|---|---|---|
| `rrf_hybrid` | 0.7983 | 0.9000 | 0.8438 | 25 |
| `bm25` | 0.7870 | 0.8750 | 0.8438 | 24 |
| `question_only` | 0.6083 | 0.9250 | 0.5833 | 15 |
| `context_no_genes` | 0.5608 | 0.6750 | 0.7083 | 15 |
| `no_context` | 0.5439 | 0.6750 | 0.6875 | 10 |
| `released_full` | 0.4945 | 0.5250 | 0.6667 | 9 |

The ordering holds. These 8 questions are now spent and must not be reused.

## What was implemented, and what was not

**Implemented: `context_no_genes`**, as the new default `ranking_strategy="question_context"`,
with `"released_v0_1_4"` preserved and test-locked so the released behaviour stays exactly
reproducible. It is the one true like-for-like comparison with the baseline — same embedder,
same `per_text` narrowing, same grader — it wins on **both** splits under **both** graders,
it raises direct evidence at 12 rather than trading it away, and it is simpler: two ranking
texts instead of six.

**Not implemented: `rrf_hybrid`**, despite topping the pre-registered metric on both splits.
It fails the protocol's equal-pool precondition and carries the lexical-grader confound. It
may well be better; this evaluation cannot show it.

Recorded before the reserved split was read: under the semantic grader `question_only`
scores 0.8423 against the hybrid's 0.8489 — inside the 0.02 simplicity band. If human
judgments resemble the semantic grader more than the lexical one, the rule would select
`question_only`, which is simpler still.

## Acquisition — 18 of 40 authorized requests

**The recency hypothesis was wrong, and the documentation says so.** Europe PMC's REST search
**already returns results by relevance by default**, so the absent sort parameter cannot
explain the corpus's recency skew. `docs/phase4/phase5_recommendations.md` R2 guessed
otherwise and is withdrawn.

| Arm | Results | Median year | pre-2015 | New to the corpus |
|---|---|---|---|---|
| A — existing plan queries | 100 | 2026 | 0 | 22 / 97 |
| B — explicit sort | 50 | 2026 | 0 | 10 / 50 |
| C — question-focused | 150 | 2026 | 0 | 113 / 146 |
| D — date-windowed | 100 | **2005** | **89** | 97 / 97 |

Every arm except the date-windowed one returns a median year of 2026 with **zero** papers
before 2015 — question-focused queries included. The skew is not caused by the query strings
and not by the sort parameter; it is in Europe PMC's relevance ranking or its index
composition, and only an explicit date restriction reaches past it.

Two of the four arm-B queries failed: the client does not accept a `sort` keyword. That is
recorded rather than worked around, since changing the production client was not authorized.

**The older papers are relevant, not merely old.** Graded by the frozen rubric:

| Question | Unrestricted | Date-windowed |
|---|---|---|
| P21 — foundational | 10 direct, median 2026 | **10 direct, median 2004** |
| P20 — contradictory evidence | not run | **14 direct, median 2003** |
| P14 — hemin differentiation | **8 direct**, median 2025 | 6 direct, median 2005 |
| P07 — CRISPRi efficiency | 0 direct | not run |

For P21 — "what was the *first* reported evidence" — the 2004 papers are the answer and the
2026 ones cannot be. P20, which asks for evidence *against* the system's central claim, draws
its highest direct count from 1990–2005: contradictory evidence lives in the older
literature. But P14 is better served by recent work, so this supports **adding** a
date-stratified arm, not preferring older papers or replacing the default. P07 finds nothing
direct in either arm — a genuine gap.

## Coverage limitations

Four questions have no directly relevant candidate in the judged pool: **P01, P03, P05,
P07**. These are limitations of the frozen corpus, not findings that the literature lacks an
answer — the acquisition experiment retrieved 234 papers absent from that corpus in 18
requests. Unjudged is reported separately from irrelevant throughout.

## Runtime

Per-strategy totals are in `ablation_*.json`. Embedding the 424-paper pool dominates
everything else; BM25 index construction and querying are negligible by comparison, and RRF
fusion is arithmetic on two rank lists.

## No significance claimed

14 development and 8 reserved questions. Differences are reported per question and in
aggregate; no statistical test was run, and the word "significant" is not used.

## What this does not show

- That better retrieval produces better Gemini interpretations. Not tested; the live pilot
  is deferred.
- That the frozen corpus contains the relevant literature. It demonstrably does not.
- Anything about human agreement. Sheets are prepared — 776 blinded rows, a 176-row pilot
  across all 22 questions — and no human has annotated.
- That `per_text=8` is the right number. It is the biggest effect found here and was **not**
  on the pre-registered candidate list, so it could not be selected. Testing it is the first
  thing a Phase 5B should do.
- **Anything about ranking algorithms over identical candidate sets.** Every comparison here
  is of complete strategies over a shared source corpus; the candidate sets differ. A
  default change waits on an equal-pool evaluation with its own fresh questions, since the
  Phase 5A reserved split is spent and must not be reused for further selection.
- That the proxy judgments establish direct experimental support. They do not. Keyword and
  semantic graders are development instruments, and they disagree enough to move BM25 three
  ranks.
