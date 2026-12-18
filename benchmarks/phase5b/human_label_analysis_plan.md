# Frozen analysis plan for the human labels

**Analyst-facing. Not part of the reviewer package.** It is kept here, outside
`annotation/`, so that it cannot be swept into a reviewer's folder by accident. A reviewer who
asks to see it may be sent it; it is not withheld, it is simply not part of the task.

Written and committed **before any annotation sheet was sent out and before any human label
exists**. Its purpose is to remove the freedom to choose, after the labels arrive, the
analysis that gives the most agreeable answer.

Frozen at the corrected Phase 5B head. Any departure from this document must be recorded as a
dated amendment below, stating what changed and why, and must not be silently applied. An
amendment dated before the first label arrives is a clarification of an under-specified rule;
one dated after is a change of method and must say so.

## 1. What is being tested

**Primary question.** Over the judged pool, do the five retrieval methods differ in the
quality of evidence a human reader judges them to return?

**Secondary question.** Does either automated proxy — the pre-registered keyword grader or
the embedding grader — track human judgment, and by how much?

The secondary question is the reason the review exists. Phase 5B's automated results are
grader-dependent in a way that no amount of further automated measurement can resolve.

## 2. Label mapping, fixed now

Two human columns are mapped to a graded gain, matching the automated rubric's scale so the
two are comparable:

| `experimental_directness` | `topical_relevance` | gain |
|---|---|---|
| `direct_experimental_evidence` | `on_topic` or `partly` | 2.0 |
| `indirect_or_review` | `on_topic` or `partly` | 1.0 |
| any | `off_topic` | 0.0 |
| `not_evidence` | any | 0.0 |

`answers_the_question` is **not** folded into the gain. It is reported separately, because a
paper can be excellent evidence bearing on a question whose answer is `no`.

**Rows marked `insufficient_information_to_judge = yes`** are excluded from the primary
metric and reported as a separate count per method. They are not scored 0: "I could not tell
from the abstract" is not "this paper is irrelevant".

**Rows marked `uncertain = yes`** are included in the primary metric and the primary metric is
also recomputed with them excluded. Both numbers are reported. If the two disagree in their
ordering of the methods, the ordering is reported as unresolved.

**`question_premise_is_sound = no`** excludes that row from nothing. It is tabulated per
question; a question that several reviewers mark unsound is reported as a defect in the
question set, and any claim resting on that question is withdrawn rather than retained.

## 3. Primary metric, fixed now

nDCG@5 over the human gains, computed per question and averaged unweighted across questions.

Depth 5 and no deeper, because the sheets judge each method's top five and nothing below it.
No human nDCG@12 will be reported from these sheets: positions 6–12 are unjudged, and
scoring them would mean imputing a label.

Reported alongside, per method: Precision@5 over gain > 0, the count of gain-2 rows, the
count of insufficient rows, and the number of questions where the method returned no row with
gain > 0.

## 4. Unjudged pairs

Every pair outside the sheet is **unjudged, not irrelevant**, and every table carries that
statement. Recall is reported only over the judged pool and is never described as corpus
recall.

The pilot sheet judges 45–50% of each method's top five; the full sheet judges 100%. A
comparative claim about the methods may be made only from the full sheet. The pilot
establishes that the task is workable and roughly how long it takes, and its numbers are
reported as a feasibility result, not as a comparison.

## 5. Agreement with the automated proxies

Per method, Kendall's tau between the human gain ordering and each automated grader's
ordering of the same judged rows, plus per-row agreement rates. Reported for both graders
side by side with no preference between them.

A proxy is described as tracking human judgment only if it agrees on both splits. One split
is not enough, and the reserved split is already spent for selection purposes.

## 6. Decision rule, fixed now

**No production default change follows from this review**, whatever it shows. The current
default `released_v0_1_4` stays until a change is authorized separately, on evidence that
includes a live end-to-end evaluation of interpretation quality rather than retrieval metrics
alone.

If the human labels favour a different method, the finding is reported and the change is
*proposed*, with the evidence and its limits stated. Better retrieval metrics are not
evidence of better biological interpretation, and this review cannot supply that evidence
because it never looks at a generated report.

## 7. What will be reported even if it is unwelcome

- A null result: methods indistinguishable under human labels.
- Disagreement between reviewers, if more than one returns a sheet, with the raw agreement
  rate and no adjudication that silently favours one side.
- Either proxy failing to track human judgment, including the keyword grader that was
  pre-registered in the protocol.
- Human labels contradicting the Phase 5B automated ordering, including any prediction
  recorded in `locked_prediction.json`.
- Questions the reviewers judge unsound.

## 8. Minimum returns

A single reviewer's sheet supports the feasibility result and the agreement analysis as
exploratory. Inter-reviewer agreement needs at least two independent sheets over the same
rows; until then no agreement rate is reported. Nothing in this plan requires a particular
number of reviewers in order to publish the negative outcome that the automated graders
cannot settle the question — that is already established and does not depend on the review.

## Amendment 1 — 2026-12-17, before any annotation sheet was distributed

Four rules the original plan left under-specified. Recorded now, while no human label exists,
so that none of them can be settled later by looking at the labels.

### 1.1 Missing judgments

A row returned with **any** of `topical_relevance`, `experimental_directness` or
`answers_the_question` left blank is a **missing judgment**. Missing judgments are:

- excluded from every metric, never imputed, and never scored 0;
- counted and reported per method and per question, beside the metric they were excluded
  from, as `missing_n` alongside `judged_n`;
- a question whose judged rows fall below **4 of its 6 pilot rows** is reported as
  **under-judged** and excluded from the per-question averages, with its exclusion named.

A method whose comparison rests on fewer than **60%** of its judged-pool rows is reported as
not comparable rather than compared on what came back. A partial return is still valuable; a
partial return silently averaged is not.

Blank `uncertain`, `insufficient_information_to_judge` or `question_premise_is_sound` are read
as `no`, `no` and `yes` — the ordinary case, which a reviewer may reasonably leave empty.
Blank `notes` means nothing.

### 1.2 Insufficient-information rows

`insufficient_information_to_judge = yes` is a judgment about the **abstract**, not about the
paper. Such a row is excluded from the primary metric and reported as its own count per
method, as the plan already states. Three further rules:

- It is **not** evidence against the paper and is never folded into `off_topic` or gain 0.
- If the reviewer also filled the relevance and directness columns, those labels are kept and
  the primary metric is **additionally** computed with insufficient rows included, using them.
  Both numbers are reported. If the two orderings of the methods disagree, the ordering is
  reported as unresolved — the same rule the plan already applies to `uncertain`.
- If **more than 25%** of a method's judged rows are insufficient, that method's metric is
  reported as abstract-limited and no comparative claim is made from it. A high insufficient
  rate may be a property of what the method retrieves, and that possibility is reported rather
  than resolved here.

### 1.3 Aggregating multiple reviewers

- Per-reviewer metrics are computed and reported **separately and in full**, always. There is
  no run in which only a pooled number appears.
- The pooled metric is the **mean of per-reviewer per-question nDCG@5**, each reviewer
  weighted equally regardless of how many rows they returned. Rows are not pooled into one
  label set, which would weight a fast reviewer more heavily.
- Where reviewers disagree on a row, **the disagreement is preserved**. No adjudication, no
  majority vote, no third reviewer called to break a tie on a row whose outcome would decide a
  comparison. Disagreement rate is a reported result.
- A pooled claim requires every contributing reviewer's ordering to agree with it. If
  reviewers order the methods differently, the pooled number is reported with the orderings
  beside it and the comparison is reported as unresolved.
- Reviewer identities are not published; reviewers are `R1`, `R2`, … in the order their sheets
  arrive.

### 1.4 Tied agreement scores

Ties are reported as ties. Specifically:

- Kendall's tau is computed as **tau-b**, which handles tied ranks, and the tie count is
  reported with it.
- Two methods whose human nDCG@5 differ by **less than 0.02** — the simplicity band already
  frozen in `protocol.md` — are reported as **tied**, and the simpler or cheaper method is
  named as such without being declared better.
- If both automated graders agree with human judgment to within 0.02 tau-b, neither is
  described as tracking human judgment better than the other. The honest report is that this
  review cannot separate them.
- A tie is never broken by adding the reserved split, by changing the depth, by dropping
  uncertain rows, or by any metric not named in this document.
- Where a tie leaves the phase's open question open, that is reported as the outcome. The
  question staying open is an acceptable result; resolving it by choosing a favourable
  statistic is not.

### 1.5 Pilot and full-sheet row identifiers are not interchangeable

Both sheets number their rows `A0001`, `A0002`, … and **the same identifier means a different
question–paper pair in each**. All 144 pilot identifiers also occur in the 316-row full sheet,
and not one of them refers to the same pair there.

Pilot labels may be carried into a full-sheet analysis, because every pilot pair is also in the
full sheet. The transfer is matched on **`(question_id, paper_key)`** from the two key files,
**never on `row_id`**. Any analysis that joins the two sheets on `row_id` is wrong and its
output must be discarded, not patched.

A reviewer who has already annotated pilot rows is given the full sheet with those pairs
pre-filled by that matched transfer, or is asked only for the remaining 172 pairs. They are
not asked to judge the same pair twice in the same session, since a second judgment of a pair
they remember is not independent of the first.

## Amendments after the first label arrives

None. Any entry here is a change of method, not a clarification.
