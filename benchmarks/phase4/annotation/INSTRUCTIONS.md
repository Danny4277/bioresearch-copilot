# Annotation instructions

You are judging two separate things. Do the relevance sheet first; the claims sheet asks a
different question and should not be coloured by it.

Nothing in these sheets tells you what any retrieval system did, or what an AI labelled
anything. Rows are shuffled within each question with a fixed seed, so their order carries
no information. Please keep it that way: do not read
`../relevance_provisional.tsv` or `../report_audit.json` before you finish.

## What you are given

| File | Rows | What to do |
|---|---|---|
| `relevance_pilot.tsv` | 110 | **Start here.** All 32 Q01 candidates plus up to six per question that the ranking strategies disagree about. |
| `relevance_full.tsv` | 484 | The complete set, if the pilot goes well. Same format and row ids. |
| `claims_pilot.tsv` | 13 | Nine claims from the v1 report and the four evidence groups of the recovered v2 report. The `report` and `prompt_version` columns say which is which — please judge them the same way regardless. |

Each relevance row carries the question in full, the paper's title, journal and year, and a
Europe PMC link. **Read the abstract at that link** — abstract text is not stored in this
repository, so the link is the source. Title alone is usually not enough.

## Relevance sheet

Fill in three columns and a reason.

**`label`** — one of:

- **`direct`** — the paper reports experimental evidence bearing on this question in a
  compatible context: MYC itself, a loss-of-function perturbation (knockdown, CRISPRi,
  knockout, degradation, inhibition), and either K562 or another human cell line where the
  paper's own claim is about the same biology. It must actually address the question.
- **`contextual`** — bears on it indirectly: a different perturbation type (overexpression,
  a chemical), a different cell line or organism, a review, a mechanism that would explain
  the answer, or methodology for the measurement. You would cite it with a hedge.
- **`irrelevant`** — does not bear on the question. Includes papers sharing a gene name but
  studying another process, and papers matched on a common word.

Work in this order and record the first thing that decides it: does the paper address the
question at all → is the target right → is the perturbation compatible → is the cell
context compatible → is there a measured experimental outcome.

**`insufficient_information`** — `yes` if the abstract does not let you tell, for example
because it is a conference abstract or the methods are not stated. Still give your best
`label`.

**`uncertain`** — `yes` if you could argue the other way. This is not a failure; it is the
most useful signal in the sheet.

**`reason`** — one line. Required for every `direct`, and for every `irrelevant` where a
keyword search would plausibly have ranked the paper highly. Optional elsewhere.

The same paper can be `direct` for one question and `irrelevant` for another. Judge each
row on its own question.

## Claims sheet

For each claim, read the cited paper(s) at the links, then answer:

**`label`** — does the cited evidence `supports`, `contradicts`, provide `contextual`
background for, or leave `inconclusive` the claim as written? The operational test for
`supports` versus `contextual`: **would removing this paper weaken the claim?** If the
claim stands unchanged without it, the label is `contextual`.

**`mechanism_support`** and **`prediction_specific_support`** — score these **separately**;
this is the distinction the rubric now turns on.

- `mechanism_support`: does the cited text establish the *general* mechanism the claim
  states? Judge against the claim as written — a claim that scopes itself ("...in carcinoma
  cells") is judged on that scope, and scoping honestly counts in its favour.
- `prediction_specific_support`: does the cited text bear directly on **MYC loss of function
  in K562** — the prediction's own target, perturbation direction and cell context?

A claim can be true and well known in the field and still be badly cited. You are judging
the citation, not the biology. Watch in particular for a citation that *assumes* the
mechanism ("a process known to be driven by MYC") rather than testing it: that is
`contextual` on the mechanism axis, not `supports`.

**`context_compatible`** — `yes` if the cited work shares the target, perturbation
direction and cell context with the prediction (MYC loss of function in K562), or if the
claim hedges the transfer explicitly.

**`overstated`** — `yes` if the claim asserts more than the abstract shows: more certainty,
more generality, or a causal reading of a correlation.

**`residual_confused_with_control`** — `yes` if the claim treats a signed token as a change
against the untreated control. Background you need: the prediction's tokens are *residuals*
against a dataset-wide mean-shift baseline, not changes against untreated cells. A claim
saying "the predicted downregulation of X" has made this error; a claim saying "the token
for X is negative relative to the average perturbation response" has not.

**`unsupported_magnitude`** — `yes` if the claim calls a residual strong, high, large,
marked or similar. The prediction carries no magnitudes, so any such word is unsupported.

**`insufficient_information`** — `yes` if the abstract does not let you decide.

## Agreement

If a second annotator covers any of the same rows, **do not discuss them first**. Raw
agreement and Cohen's kappa are computed on the independent labels, then disagreements are
resolved by discussion and what changed is recorded. With one annotator no agreement
statistic is computed, and none will be invented.

## What happens to your labels

They replace the provisional AI labels for the rows you cover. Results are then recomputed
and reported **separately** from the provisional figures; the two are never averaged. The
provisional labels stay in the repository, still marked provisional, so the difference can
be seen.
