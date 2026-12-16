# Phase 5B relevance rubric

Frozen with `protocol.md`, before any ranking was examined. Identical grading to Phase 5A,
with one addition made explicit: **topical relevance and experimental directness are
recorded on separate axes and never collapsed into a single score.** A paper can be
squarely on topic and still not be experimental evidence for the specific claim; that
combination is informative and must survive into the annotation sheets.

All labels used in Phase 5B's own experiments are AI-generated proxies. They are not
independent human validation.

---

# Phase 5A relevance rubric — frozen before any ranking was computed

Carried over from Phase 4's rubric, which was itself fixed before Phase 4's measurements,
with the Phase 5A additions marked below. Freezing it here means the grading scheme cannot
be adjusted to suit a result.

## Phase 5A additions

**Graded relevance, used for nDCG@12.** `direct` = 2, `contextual` = 1, `irrelevant` = 0.

- **direct** — the paper reports experimental evidence bearing on what the question asks,
  in a system where the answer would transfer. For a question that names K562 or MYC loss of
  function, direct requires that system.
- **contextual** — relevant background: the right mechanism in another cell type, the right
  cell type under another perturbation, or a review that frames the question. **Papers from
  other cell types are not downgraded to irrelevant** merely for that; for several questions
  they are the best evidence that exists.
- **irrelevant** — no bearing on the question.

**Insufficiency is a finding, not a gap to fill.** Where a question has no `direct` paper in
the pool, record it as a coverage limitation. Do not promote a `contextual` paper to
`direct` to produce an answer.

**Contradictory evidence stays.** A paper reporting the opposite of the prediction is
`direct` if it bears on the question. P20 exists to find such papers; grading them down
would defeat it.

---

Two separate annotation jobs. They answer different questions and must not be merged:

- **Relevance** (Track B): does this paper bear on this question? Judged per
  question–paper pair, without reference to any system's score or rank.
- **Evidence support** (Section 4): does this cited paper support the claim the report
  attached to it? Judged per claim in a recorded report.

A highly relevant paper can still fail to support a particular claim. Keep the two apart.

## Provisional versus reviewed

Every label in `*_provisional.csv` was written by Claude (an LLM) reading the title and
abstract against this rubric. **Provisional labels are not expert ground truth and must
never be reported as independent validation.** They exist so the pipeline can be built
and a pilot number can be seen. The `*_template.csv` files are the same rows with the
label column blank, for a human annotator. When reviewed labels exist, results are
recomputed and reported separately, and the two are never averaged.

## Part 1 — Relevance (Track B)

Judge the paper against the question **and** the experimental context of the prediction:
MYC, CRISPRi knockdown, K562.

| Label | Code | Meaning |
|---|---|---|
| Directly relevant | `direct` | Reports experimental evidence that bears on this question in a compatible context. Compatible means the same target (MYC), a loss-of-function perturbation, and either K562 or another human cell line where the paper's own claim is about the same biology. The paper must actually address the question, not merely mention the words. |
| Contextually relevant | `contextual` | Bears on the question indirectly: a different perturbation type (knockout, overexpression, inhibitor), a different cell line or organism, a review, a mechanism that would explain the answer, or methodology for the measurement. A reader would reasonably cite it with a hedge. |
| Not relevant | `irrelevant` | Does not bear on the question. Includes papers that share a gene name but study another process, another disease context with no transferable claim, and papers matched on a common word. |

Decide in this order, and record the first that applies:

1. **Does the paper address the question at all?** If the question's biological claim is
   not examined, it is `irrelevant`, however many keywords match.
2. **Is the target right?** MYC itself, or a direct regulator or target where the paper's
   claim is about MYC's role. A paper about an unrelated gene is `irrelevant`.
3. **Is the perturbation compatible?** Loss of function (knockdown, CRISPRi, knockout,
   degradation, inhibition) supports `direct`. Overexpression or correlation only is at
   most `contextual`.
4. **Is the cell context compatible?** K562 or another human erythroleukemia or leukemia
   line supports `direct`. Other human lines, primary cells or model organisms are at
   most `contextual`.
5. **Is there an experimental outcome?** A measured transcriptional or phenotypic result
   supports `direct`. A review or a prediction is at most `contextual`.

Rules that keep the labels honest:

- **Never assign relevance from an embedding score, a rank or which system retrieved the
  paper.** The annotator sees title and abstract only.
- A paper may be `direct` for one question and `irrelevant` for another. Judge each pair.
- If the abstract is too thin to tell, label `contextual` and set `uncertain = yes`.
- Record a one-line reason for every `direct`, and for every `irrelevant` that a keyword
  search would have ranked highly.

### Graded gain for nDCG

`direct` = 2, `contextual` = 1, `irrelevant` = 0. Fixed before any metric was computed.

## Part 2 — Evidence support (Section 4)

For each claim in a recorded report, with its cited paper:

| Label | Code | Meaning |
|---|---|---|
| Supports | `supports` | The cited abstract reports a result that makes the claim more likely, in a compatible context. |
| Contradicts | `contradicts` | The cited abstract reports a result incompatible with the claim. |
| Contextual | `contextual` | The abstract provides background, mechanism or a related finding, but does not test the claim. |
| Inconclusive | `inconclusive` | The abstract bears on the claim but its result is mixed, underpowered, or does not settle it. |

These are the four categories the application already uses. The operational test for
`supports` versus `contextual` is: **would removing this paper weaken the claim?** If the
claim would stand unchanged, the label is `contextual`.

### General mechanism versus this specific prediction

**Score these separately. Collapsing them is the single most common labelling error found in
both recorded reports.**

- **`mechanism_support`** — does the cited text establish the *general* biological mechanism
  the claim states? Judge the citation against the claim as written. A claim that scopes
  itself honestly ("...in carcinoma cells") is judged on that scope, and the scoping counts
  in its favour here.
- **`prediction_specific_support`** — does the cited text bear directly on **MYC loss of
  function in K562**: the prediction's own target, perturbation direction and cell context?

The four combinations and what each means:

| mechanism | prediction-specific | Reading |
|---|---|---|
| supports | supports | Direct support. Rare, and the only case where an unhedged `supports` is fully earned. |
| supports | contextual | The mechanism is real but was shown elsewhere. The claim needs a hedge; the report's label should be `contextual` unless the claim itself scopes the transfer. |
| contextual | contextual | The citation does not even establish the general mechanism — it may assume it, or perturb a different gene. Label `contextual` at best. |
| inconclusive | anything | The cited text works against the claim's strength, for example by calling an effect "transient and reversible" while the claim calls it a block. |

A claim can be true, well-known in the field, and still badly cited. You are judging the
citation, not the biology.

Additional per-claim fields, each yes/no with a reason:

- `context_compatible` — same target, perturbation direction and cell context as the
  prediction, or an explicitly hedged transfer.
- `overstated` — the claim asserts more than the cited abstract shows (certainty,
  generality, or a causal reading of a correlation).
- `residual_confused_with_control` — the claim treats a token's direction as a change
  against the untreated control. Token signs are residuals against a dataset-wide
  mean-shift baseline, so this is a specific, checkable error.
- `unsupported_magnitude` — the claim calls a residual "strong", "high", "large" or
  similar. The prediction carries no magnitudes, so any such word is unsupported.
- `quotation_verified` — the excerpt appears verbatim in the cited title or abstract.
  This is also checked mechanically by the application.

## Disagreement

If two or more annotators label the same rows, report raw agreement and Cohen's kappa
**before** resolving anything, then resolve by discussion and report what changed. With a
single annotator, say so and do not report an agreement statistic.
