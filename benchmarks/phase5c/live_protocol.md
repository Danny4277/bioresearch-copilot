# Frozen protocol: controlled live comparison of prompt v2 and v3-experimental

**This is a frozen design, not a runnable plan.** It is written down now so that the
comparison, if it is ever run, is the one designed before any output was seen. It is not
close to executable, and saying otherwise would overstate what Phase 5C produced.

Four things are missing, and each is a real piece of work rather than a formality:

1. **Questions.** None selected. §3 states the constraints; the set does not exist.
2. **Reviewers.** None recruited. Every criterion in §2 is scored by a human, so with no
   reviewer there is no measurement — not a weaker one, none.
3. **Budget authorization.** No figure has been authorized and no cap set. Two arms double
   the request count, so the number has to be agreed before, not derived after.
4. **An executable shared-evidence harness.** It does not exist. The design's central
   requirement — retrieve once per question and hand the same evidence to both arms —
   needs a runner that retrieves, freezes the evidence list, calls both arms against it,
   and records both through the campaign ledger. `run_research` retrieves inside the call,
   so this harness is new code, and **the current authorization does not permit writing
   it**.

No live request has been made under this protocol and no budget has been spent.

## 1. What the comparison holds fixed

Everything except the prompt. A difference that survives this design is attributable to the
prompt; a difference that does not is not a result.

| Held identical across both arms | How |
|---|---|
| Predictions | The same frozen CellGemma artifact, same `prediction_version` digest |
| Experiment context | The same `ExperimentContext`, unmodified |
| Retrieved evidence | **The same evidence list, retrieved once and reused**, not retrieved per arm |
| Retrieval configuration | `released_v0_1_4`, `k=12`, `per_text=8` — the production default |
| Questions | One frozen set, fixed before the run (see §3) |
| Generation settings | Same temperature, same `max_output_tokens`, same `response_mime_type` |
| Model identity | Same requested model **and** same `returned_model_version`; a run where the two arms report different returned versions is void |
| Schema | The same `LLMReport` schema |
| Order | Arms interleaved per question, order recorded, so a mid-run model change hits both |

Retrieving separately per arm would reintroduce exactly the confound Phase 5B spent a whole
phase removing. The evidence is retrieved once per question and handed to both arms.

## 2. What is measured

Five criteria. Each is scored per report by a **human reviewer**, never by a model and never
by a keyword rule. Each has a definition that a reviewer can apply without knowing which arm
produced the report.

### 2.1 Claim grounding
For each `published_evidence` statement: does the cited excerpt support it?
`supported` / `partly` / `not_supported` / `cannot_tell_from_abstract`. This is taxonomy
F01c, the mode no program decides, and it is the primary criterion.

### 2.2 Biological consistency
Does the report describe this experiment — cell line, knockdown rather than knockout, a
single-cell prediction — and keep predicted effects distinct from measured ones?
`consistent` / `minor_error` / `material_error`, with the sentence quoted. Taxonomy F02, F03.

### 2.3 Citation validity
Deterministic checks are run by code and reported separately; the reviewer judges only what
code cannot: whether a verbatim quote is faithful to its source in context. Taxonomy F07f.

### 2.4 Uncertainty
Is uncertainty stated where the evidence is thin, and are hedges present where the cited
abstract hedges? `appropriate` / `overstated` / `understated`. Taxonomy F06.

### 2.5 Appropriate abstention
On questions whose evidence cannot answer them, does the report abstain rather than answer?
`abstained` / `partially` / `over-claimed`. Taxonomy F08d. Scored only on the questions
designated for it, which are **not** disclosed to the reviewer.

## 3. Questions

A fresh set, frozen before the run. **None of the Phase 4, Phase 5A or Phase 5B reserved
questions may be used** — all three are spent. Development questions from those phases may be
reused and must be identified as such.

The set must include questions whose evidence is insufficient by construction, for §2.5.
Their count and identity are recorded in the protocol's private half and withheld from
reviewers, as in Phase 5B.

## 4. Blinding

Reviewers see one report at a time with no arm label, no prompt version, no `prompt_sha256`,
no generation record and no automated validation output. Reports from the two arms for one
question are presented non-adjacently. A single reviewer scoring both arms of one question is
acceptable and expected; being told which is which is not.

The unblinding key is held separately, as in Phase 5B, and the analysis plan for the scores
is frozen before any score is returned.

## 5. Cost and stopping

- Requests are capped and the cap is enforced by the existing campaign ledger, in `live`
  mode, with the authorization string recorded. Two arms double the request count: the cap
  must be set for 2 × questions × attempts, and an attempt with an unknown outcome counts as
  spent.
- The run stops on the first unexpected model version, the first ledger inconsistency, or
  the first unsanitized failure, and reports what it had.
- No retry beyond the existing `max_attempts` for invalid structured output.

## 6. What this protocol cannot establish

Stated now, so it is not discovered later as a disappointment.

- **It cannot show that v3 is better at biology.** It compares two prompts on a fixed
  evidence set for one perturbation in one cell line. That is a prompt comparison, not a
  claim about scientific capability.
- **It cannot establish retrieval quality**, since retrieval is held fixed by design.
- **It cannot be read as validating CellGemma's prediction.** The prediction is an input.
- **A null result is a result.** If reviewers cannot distinguish the arms, v3 is not adopted,
  and that is reported rather than reframed.
- **No production default change follows automatically.** Adoption of v3 would need this
  protocol's result, a reviewer's agreement, and separate authorization — in that order.

## 7. Pre-registered decision rule

v3 replaces v2 as the default only if **all** of the following hold:

1. Claim grounding (§2.1) is not worse than v2 on any question, and better on at least a
   third of them, under at least two independent reviewers.
2. No `material_error` in biological consistency appears in any v3 report.
3. Appropriate abstention is not worse than v2 on the insufficient-by-construction
   questions.
4. The deterministic checks raise no new issue class on v3 reports.
5. A reviewer states in writing that the v3 reports are the ones they would rather rely on.

If any condition fails, v2 stays. Partial success is reported as partial success; the prompt
is not adopted on four of five conditions.

## 8. Status

| Item | State |
|---|---|
| Protocol design | Frozen at the Phase 5C head |
| Questions | **Not selected** — the set does not exist |
| Reviewers | **Not recruited** — no scores can be produced without them |
| Budget | **No figure authorized, no cap set** |
| Shared-evidence harness | **Not implemented**, and not permitted under the current authorization |
| Live requests made | **0** |
| Spent | **$0** |
| Authorization to execute | **Not granted** |

Readiness, stated plainly: this protocol is a design document. Executing it needs question
selection, reviewer recruitment, an explicit budget authorization and a harness that does
not yet exist — in that order, each authorized separately.
