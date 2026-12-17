# Frozen analysis plan for the human labels

Written and committed **before any annotation sheet was sent out and before any human label
exists**. Its purpose is to remove the freedom to choose, after the labels arrive, the
analysis that gives the most agreeable answer.

Frozen at the corrected Phase 5B head. Any departure from this document must be recorded as a
dated amendment below, stating what changed and why, and must not be silently applied.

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

## Amendments

None.
