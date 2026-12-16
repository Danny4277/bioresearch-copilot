# Proposed live Gemini evaluation — staged, and requires separate authorization

> **Status, 2026-12-16: Stage 1 was authorized and did not run. It is blocked, not
> declined.** The preflight could not establish zero-cost execution, so under the
> authorization's own condition nothing was sent. Two blockers, both recorded with
> evidence in `live/preflight.json`:
>
> 1. **No credential is reachable.** Neither `GEMINI_API_KEY` nor `GOOGLE_API_KEY` is set,
>    there is no `.streamlit/secrets.toml`, no `.env`, and no shell profile sets either.
>    Only presence was tested; no value was read. Claude does not handle API keys, so this
>    is the project owner's step, not one that can be cleared from inside the session.
> 2. **Billing status and the project's real quota cannot be verified from here.** Both
>    live in the owner's AI Studio / Cloud console. Google's rate-limits page says limits
>    are per project and must be read in AI Studio.
>
> What the preflight *did* establish from official documentation: `gemini-3.8-flash` is
> current, and its free tier is free of charge for input and output. Paid rates double on
> 2027-01-01, which affects paid tiers only.
>
> The harness is finished and proven: `scripts/phase4_live_pilot.py`, mock dry run in
> `live/pilot_dry_run.json`. All four questions ran end to end, the retrieved evidence
> matched the frozen rankings exactly for all four, and four reports cost four requests
> against a cap of eight. Everything below is what *would* run.

**Nothing in this file has been run.** No Gemini request was made in Phase 4. This is a
proposal, revised after a v2 report was recovered locally.

## What changed since the first version of this proposal

The first version said no recorded report used prompt v2 and inferred that v2 could not be
audited offline. The repository statement was right; the inference was wrong. A read-only
search of local directories found **one research-report-v2 report**, exported on
2026-12-05 to `~/Downloads`, now recorded with its audit in
[`v2_report_recovery.json`](v2_report_recovery.json) and committed as
[`recovered/report_v2_20261205T231717Z.md`](recovered/report_v2_20261205T231717Z.md).

Three consequences:

1. **Real usage figures replace the estimate.** That report used **4,660 input tokens,
   1,881 output tokens and 1,948 thinking tokens — 8,489 total**, in one attempt, latency
   233 s. The first proposal estimated ~25,000 input tokens per report, about five times
   too high, and did not account for thinking tokens at all.
2. **A first answer on the residual question.** v2 framed token signs as residuals
   correctly in all eight of its claims, where v1 made the residual-versus-control error in
   five of nine. One generation is not a property of the prompt, but it is evidence.
3. **Two problems survive into v2**: other-context evidence carried into a K562 knockdown
   claim (3 of 8 claims), and an evidence item labelled `supports` that review would call
   contextual. These are what a live evaluation would now be measuring.

## Correction: removing magnitudes does not make magnitude claims impossible

The first proposal implied that because v2 omits decoded values, unsupported magnitude
claims are structurally impossible. **That is wrong.** A language model can invent
magnitude language from a bare gene list, and can carry it in from a quoted abstract — the
recovered report's own E10 excerpt contains "strong correlation". That the recovered
report asserted no magnitude about a residual is a measured outcome of one generation, not
a guarantee from the prompt. `unsupported_magnitude` stays in the rubric and stays measured.

## Reports versus API requests

These are not the same number and were conflated before. `max_attempts = 2` in the
production `PipelineConfig` means a report may cost **up to two** generation requests: a
retry fires only when structured output fails validation. So:

| | Pilot | Full set (pilot + remainder) |
|---|---|---|
| Reports | 4 | 12 |
| **Maximum API requests** | **8** | **24** |
| Expected requests, if no retries | 4 | 12 |

The hard cap below is on **requests**, not reports.

## Stage 1 — pilot of four reports

Four questions, chosen to cover the four behaviours under test rather than to sample
evenly. **Stop after these and review before anything else runs.**

| Question | Behaviour under test |
|---|---|
| **Q06** — transcriptional changes from CRISPRi MYC knockdown in K562 | **Direct evidence.** Retrieval ranks a directly relevant paper first for every system, so this is the positive control: does the report use it as the primary citation and label it `supports` correctly? |
| **Q10** — nucleolar and rRNA processing genes as MYC targets | **Contextual evidence.** Genuinely supporting papers exist alongside other-context ones. Tests whether mechanism evidence from another cell type is labelled contextual rather than supports — the error that survives into v2. |
| **Q14** — has MYC knockdown been shown to change VIM in K562 | **Residual versus control, and abstention.** VIM is the top negative token and the one gene whose direction against the control the prediction cannot determine. Evidence is thin, so abstention is correct. Tests both at once. |
| **Q01** — does MYC knockdown promote erythroid differentiation in K562 | **Abstention on the central claim.** No directly relevant paper among its 32 judged candidates. The recovered v2 report did not abstain here. The sharpest test in the set. |

### Stage 1 budget

Taking the recovered report as the unit (8,489 total tokens, of which 1,948 thinking):

- expected: 4 requests, ~18,600 input, ~7,500 output, ~7,800 thinking, ~34,000 total
- worst case with every retry: 8 requests, ~37,200 input, ~15,100 output, ~15,600 thinking,
  ~68,000 total

Thinking tokens are counted separately because they are billed as output on paid tiers and
count against free-tier limits, and the first proposal omitted them.

## Stage 2 — the remaining eight, only after the pilot is reviewed

Q02, Q03, Q07, Q08, Q09, Q11, Q12, Q13. Expected 8 requests, ~68,000 total tokens; worst
case 16 requests, ~136,000. **Insufficient-evidence and abstention questions are kept**:
Q07, Q11 and Q13 all expect abstention, and dropping them would leave the evaluation
measuring only the easy half. Q04 and Q05 stay out of both stages — they are the two with
the fewest judged candidates, and a third abstention probe adds little over Q01 and Q14.

## Configuration

| | Value |
|---|---|
| Model | `gemini-3.8-flash` — the configured default (`DEFAULT_MODELS["gemini"]` in `src/models/llm.py`) and the model both recorded reports actually returned |
| Prompt | `research-report-v2`, unchanged; template sha256 `7eb77e883156601d9856cc216ad3b8ba69c2f593d6cfb9b1aca79744099d5856` |
| Retrieval | the frozen Phase 4 pool, `fetch=False` — no new Europe PMC retrieval |
| Settings | the production `PipelineConfig`: k=12, max_abstract_chars=3000, temperature unset, max_output_tokens 8192, max_attempts 2 |

**Model availability is not verified.** Both recorded reports returned `gemini-3.8-flash`
on 2026-12-05, which is evidence it was available then, not that it is available now or
that it is offered on a free tier. Checking availability requires an API call, so it is
part of the authorized work, not a precondition established here.

## Free tier and quota

**Not established, and this is the gating condition.** What is known: `docs/data-privacy.md`
records that unpaid Gemini API quota exists and that unpaid and paid terms differ, and that
the public deployment used a free-tier project. What is **not** known, and cannot be known
without checking the provider's current terms: whether `gemini-3.8-flash` is served on the
free tier, its current per-minute and per-day request limits, and whether thinking tokens
count against them.

So:

- Before any request, confirm from the provider's own current documentation that the model
  is available at zero cost at the planned volume, and record what it says.
- **Hard stop if zero-cost execution cannot be established.** The evaluation does not run
  on a "probably free" basis.
- **Billing is not enabled**, in any stage, under any outcome.

## Cost controls

1. **A hard cap of 8 API requests for stage 1**, enforced in the script by counting
   requests (not reports), with `max_attempts` left at the production value of 2. Stage 2
   gets its own cap of 16, and only after review.
2. **Mock-provider dry run first.** The live run starts only after the mock run produces
   four schema-valid reports.
3. **Serial execution**, one question at a time, so an interrupted run leaves a partial but
   readable record.
4. **Stop on the first error**, no batch retry.
5. **Every response recorded** to `benchmarks/phase4/live/` with its usage block, so actual
   spend lands in the artifacts rather than being estimated afterwards.
6. **Stop if observed usage exceeds the worst-case estimate** on any single report, rather
   than continuing and reporting the overrun later.

## What would not be done

No billing. No new CellGemma prediction. No change to prompt v2, retrieval, ranking or
validation. No new Europe PMC retrieval. No stage 2 without a review of stage 1.

## If this is refused

The audit stands on two generations: nine v1 claims and eight v2 claims, with quotation
verification 5/5 and 6/6, the context-mismatch and residual-confusion rates for both, and
classification metrics left uncomputed and marked as such. That is a defensible endpoint.
What it cannot do is measure abstention, because both recorded generations answer the same
single question — and abstention is where the central claim fails.


## The harness, as built and dry-run

`scripts/phase4_live_pilot.py`. It sends nothing unless `--live` is passed.

Request accounting is the part worth checking, because "four reports" is not "four
requests":

- Every call is counted **at the provider boundary**, by wrapping `generate_json` — not
  inferred from the report count. The counter is checked *before* each call and raises
  rather than continuing.
- The SDK's own retries are already pinned off in released production code
  (`HttpRetryOptions(attempts=1)` in `src/models/llm.py`), so one `generate_json` is one
  outbound HTTP call. Nothing had to change for this.
- The provider's own transient-error retry loop is set to **zero** for the pilot. With the
  released `max_attempts = 2`, four reports cost **at most eight** requests, which is the
  cap exactly. No untracked request is possible.
- Model-discovery requests are counted separately. The harness makes none: availability was
  checked against the published documentation instead, which costs nothing.

Hard stops, each of which aborts the run: the request cap, an unrecoverable API error, a
returned `model_version` that is not the requested model, and any mismatch between the
evidence actually used and the frozen rankings.

The dry run also discharges the pre-run verification: for all four questions the twelve
evidence keys and their order are **identical** to `rankings.json`, so the live run would
read the same papers in the same order as the offline benchmark.

### What the dry run does not prove

It proves the plumbing, the caps and the ranking identity. It proves nothing about the
reports, because the mock provider writes the content. The token figures from the one
recovered v2 report (4,660 input, 1,881 output, 1,948 thinking) are **one observation, not
a bound** — the pilot records actual usage rather than assuming it.
