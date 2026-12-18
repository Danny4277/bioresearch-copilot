# Phase 4 corrections

Every statement corrected after the first Phase 4 commit
(`4e766b744d99726da2fd9d84d971f88a4cc67ff0`), with what was wrong and what replaced it.
**No measured result was changed.** Every number in
`track_a_biological_consistency.json`, `rankings.json`, `retrieval_metrics.json` and
`relevance_provisional.tsv` is as first measured; a programmatic comparison over all 201
numeric and boolean values in the Track A artifact before and after confirms no change.
New analyses are additive and live in separate files.

## Track A — what the paired baseline actually is

| | |
|---|---|
| **Was** | "the token sign simply repeats the direction of this dataset's own mean perturbation response on 412" |
| **Wrong because** | The paired comparison uses `np.sign` of **CellGemma's clipped baseline-minus-control vector**, `max(0, control + mean_delta_global) − control`. That is the model's own shipped quantity, not the measured mean shift over the dataset's 2,176 targeting rows. |
| **Now** | The vector is named explicitly wherever the comparison is described, and `track_a_sensitivity.json` keeps four quantities apart: measured change against control, measured mean shift, measured residual, and the CellGemma vector. |
| **Measured follow-up** | The zero floor changes the value on **371 of 437 genes** and the sign on 7; raw and clipped correlate at Spearman 0.998. So `mean_delta_global` and "CellGemma's mean shift" are not interchangeable names, though for sign purposes they rarely differ. |

Key names inside the frozen JSON still read `mean_shift` for continuity with the first
release; a `baseline_identity` field now states what they mean.

## Track A — the chance-level claim

| | |
|---|---|
| **Was** | "Against the residual it should do no better than chance by construction." |
| **Wrong because** | Two separate errors. A residual that averages to zero over *perturbations for a gene* says nothing about the sign balance of one perturbation's residuals *across genes*. And the vector being scored is not the mean shift that was subtracted, so nothing follows "by construction" in any case. |
| **Now** | The agreement is reported as measured, with the residual sign distribution stated: **189 positive, 248 negative**, so a constant all-negative prediction scores **0.5675**, not 0.5. That is the floor the 0.744 figure should be read against, alongside the paired comparison. |

## Track A — the net +11, reconciled

The gain over the baseline was stated without showing where it comes from. It now
decomposes exactly, and the decomposition is asserted by a test:

| Case | Count | Prediction right | Baseline right | Net |
|---|---|---|---|---|
| Prediction repeats the baseline direction | 412 | — | — | 0 |
| The two point opposite ways | 18 | 12 | 6 | **+6** |
| Baseline has no direction (vector is exactly 0) | 7 | 5 | 0 | **+5** |
| | | 325 | 314 | **+11** |

The +5 is a gain over a baseline that declines to answer, not over a wrong answer. Worth
saying plainly: the model's advantage over its own shipped vector is six genes of genuine
disagreement plus five of abstention.

## Track A — two new baselines

- **Sign permutation on the same 437 genes.** The frozen random baseline re-draws genes
  *and* permutes signs, mixing gene selection with direction assignment. The new one
  permutes signs only: mean 0.5083, **0 of 1,000 draws at or above the observed 0.7437**.
  Both are reported; neither is a significance test.
- **Leave-MYC-out mean shift.** The MYC row is one of the 2,176 targeting rows defining the
  measured mean shift, so it contributes to its own baseline. Removing it moves the shift
  by at most 0.000677, flips **no** residual sign, and leaves the figure at 325/437. Derived
  algebraically from the frozen quantities, with no second read of the dataset.

## Retrieval — what was judged

| | |
|---|---|
| **Was** | "8 of 14 questions have no directly relevant paper anywhere in the judged pool"; "no system can retrieve support for it because the pool contains none" |
| **Wrong because** | It reads as though all 424 pooled papers were judged for every question. They were not: judgments cover each question's union of the four systems' top 12 — 30 to 40 candidates, 484 judgments in all. |
| **Now** | "no directly relevant paper **among the candidates judged for them**". For Q01: none of its **32** judged candidates directly tests the claim, so **no system surfaced one into its top 12** — not that the pool contains none. The other 392 papers were never judged and are not assumed irrelevant. |

## Retrieval — what the coverage probes show

| | |
|---|---|
| **Was** | The probes were presented as closing the Q01 gap. |
| **Wrong because** | They show that **related** older work on MYC, K562 and differentiation is reachable through the same public interface. They do not establish that a paper giving **direct experimental support** for Q01 exists, and no probe result was judged against the rubric or added to the frozen pool. |
| **Now** | Stated as a limit in both `coverage_probe.json` and the findings; whether such a paper exists is listed as a question for a domain reader. |

## Retrieval — the Europe PMC row is not like-for-like

BM25, the embedder and the full strategy each rank the whole 424-paper pool. Europe PMC's
ordering covers only the papers its own keyword query returned for that question, at most
25, which it had no opportunity to expand — so its recall in particular is bounded by that
subset. The table now carries a footnote, and `retrieval_metrics.json` a
`candidate_set_asymmetry` field. The like-for-like comparison is among the three full-pool
rankers; the full strategy still ranks last among those.

## Retrieval — the six 2027 records

Resolved individually against Europe PMC's `pubYear`, `firstPublicationDate`,
`electronicPublicationDate` and `journalInfo`. All six were **first published online
between September and November 2026** and assigned to a 2027 journal issue — five to a
January 2027 volume-one issue, one to a March 2027 print issue. Europe PMC's `pubYear`
follows the issue year. **Legitimate future issue dates, not metadata errors and not
online-first ambiguity.** Read the 2027 bucket as 2026; the recency skew is unchanged.

## Retrieval — the reserved split is spent

It was held out until the evaluation code was fixed and reported separately, which is what
it was for. It has now been examined. These fourteen questions are **not** an untouched
test set for any future retrieval optimization; that needs a new held-out set drawn before
the change. Recorded in `retrieval_metrics.json` as `split_status`.

## Reports — a v2 report exists

| | |
|---|---|
| **Was** | "No recorded report was generated with prompt research-report-v2", and from it: v2 cannot be audited offline. |
| **Wrong because** | The repository statement was correct and remains so. The *inference* was not: absence from the released repository does not establish that none was ever generated. |
| **Now** | A read-only search found one, exported 2026-12-05 to `~/Downloads`, recovered and audited in `v2_report_recovery.json`. Its excerpts verify 6/6. v2 avoided the residual-versus-control error in all eight claims where v1 made it in five of nine; the evidence-label and context-mismatch problems persist. |

## Reports — magnitude claims are not structurally impossible

| | |
|---|---|
| **Was** | Implied that because v2 omits decoded values, unsupported magnitude claims cannot occur. |
| **Wrong because** | A language model can invent magnitude language from a bare gene list, or carry it in from a quoted abstract — the recovered report's own E10 excerpt contains "strong correlation". |
| **Now** | Zero magnitude claims in the recovered report is reported as a measured outcome of one generation, not a property of the prompt. `unsupported_magnitude` stays in the rubric and stays measured. |

## Live evaluation — reports versus requests, and real usage

The first proposal conflated reports with API requests and estimated usage from the v1
report at roughly 25,000 input tokens each, omitting thinking tokens entirely. The
recovered v2 report gives the real figures: **4,660 input, 1,881 output, 1,948 thinking,
8,489 total**, one attempt — about five times smaller than the estimate. With
`max_attempts = 2`, *n* reports cost **up to 2*n* requests**; the proposal now caps
**requests**, stages a four-report pilot before the remaining eight, keeps the abstention
questions, states that model availability and free-tier eligibility are **not** established
and must be checked from the provider's current documentation, and **stops outright if
zero-cost execution cannot be established**.

## Annotation sheets — made fit for a human

The first templates carried identifiers only: `Q01`, `MED:34372874`, and blank columns. No
question text, no title, no way to reach the paper. They are replaced by sheets in
`annotation/` that carry the question in full, the title, journal and year, and a Europe
PMC link, with the allowed labels written into the column headers and explicit
`uncertain` and `insufficient_information` columns. Rows are shuffled within each question
under a fixed seed, and no system name, ranking position or provisional label appears
anywhere — asserted by tests. A 110-row stratified pilot covers all 32 Q01 candidates plus
up to six per question that the strategies disagree about, alongside the nine claims.

## Phase 4C corrections

**C9. The v2 evidence-label audit contradicted itself.** It reported "1 of 4" agreement and
also called the DCTPP1 item "reasonably supports". Both were about different axes and
neither said so. Replaced by `reconciled_evidence_label_audit` in `v2_report_recovery.json`,
which scores every item on two axes — whether the citation establishes the *general*
mechanism, and whether it bears on *this* prediction (MYC loss of function in K562). The
original text is kept with a `superseded_note`. Agreement is now stated twice, honestly: 1
of 4 on the label as written, 2 of 4 on the mechanism axis, 0 of 4 on direct support for the
prediction.

**C10. "The absence of v2 reports does not establish that none were generated" applied to my
own reasoning too.** Noted in the previous round; the reconciliation adds the consequence,
which is that the one recovered report is a single observation and its token usage is **not
a maximum**. The pilot records actual usage rather than assuming the recovered figures.

**C11. "Four reports" is not "four requests".** The earlier proposal capped reports. With
`max_attempts = 2` a report can cost two requests, so the cap is now eight requests counted
at the provider boundary, enforced before each call.

## Phase 4 harness correction

**C12. The first mock dry run failed, and was reported as a success.** Independent review
found that all four reports in `pilot_dry_run.json` had status `llm_error`.
`MockLLMProvider()` was constructed with no configured responses, so every call raised
`LLMError`; the production pipeline catches that and returns a failed report. Two
observations made the failure look like a success, and both were real but irrelevant:
retrieval runs *before* generation, so the frozen-ranking check genuinely passed, and the
request counter genuinely incremented, because a failed call does reach the provider. What
was never exercised was generation, structured-output validation, or anything downstream of
it. The claim of "four completed reports, end to end" was wrong, and the status field —
which was in the artifact all along — would have shown it.

The fix is a deterministic, schema-valid mock responder (`scripts/phase4_mock_fixture.py`)
that quotes verbatim text out of the prompt's own evidence blocks, so validation checks real
excerpts against real abstracts. The corrected dry run yields four `complete` reports with
12/12 excerpts verified each. The failed artifact is preserved as
`live/pilot_dry_run_FAILED_20261216.json`.

**Mock outputs are engineering verification fixtures, not scientific evaluation results.**
Every fixture statement is prefixed `FIXTURE` for that reason. The corrected dry run says
the harness works; it says nothing whatever about prompt v2.

**C13. The harness now fails closed.** It previously continued to the next question after a
failed generation, which is how four failures became a four-report run. It now stops on
`llm_error` or `invalid_output`, stops on a returned model identity that is absent or
unexpected, verifies **all four** frozen rankings before the first provider call so a
mismatch costs zero requests, persists accounting after every question, refuses to start a
live run when one already exists, and refuses to start without the owner's recorded
confirmation and a check that the installed SDK really honours `attempts=1`.

**C14. A manual confirmation is not independent verification.** The confirmation file
records that the project owner states they checked free-tier eligibility, billing status,
credential/project correspondence and remaining quota. It does not verify any of it — the
billing configuration is in the owner's console and is not reachable from the script. The
artifact says so in the field itself, not only in prose.

## Phase 5A: the three deferred harness defects

Fixed on `phase5a-retrieval-improvements` as a separate commit before any retrieval work.
Phase 4's own artifacts are unchanged. **No live request is authorized even now.**

**C15 (L1). `--allow-rerun` is removed, and its two false claims with it.** The flag's own
message promised a "new timestamped run" and that "the request budget is per run and is NOT
reset by a rerun". Both were untrue: nothing assigned a timestamped name, so a rerun
overwrote `pilot_run.json`, and the counter lived in memory, so every process started at
zero. Replaced by `scripts/phase4_campaign.py`: a campaign directory with an id, a
cumulative cap enforced from a durable ledger, outputs under `runs/` that are timestamped
and collision-checked, an exclusive lock so two processes cannot spend the same budget, and
a refusal to create a campaign over an existing one. A live run now requires
`--campaign <dir>`; there is no way to reset or extend a partially consumed campaign, and a
further batch needs a new campaign with its own authorization.

**The counting rule is conservative: `ok`, `error` and `unresolved` all count as spent.** An
attempt whose outcome is unknown is charged, because under-counting risks real money while
over-counting costs only a report. An unresolved attempt also blocks further provider calls
until it is dealt with deliberately.

**C16 (L2). Accounting moved to the provider-attempt boundary.** It was written once a
question finished, so a crash between a question's two attempts lost everything spent on it.
Each attempt is now reserved in the ledger *before* the provider is called and resolved
after, with outcome, returned model identity, token usage (kept on failures too), timing and
failure text. The ledger is append-only JSONL, each line flushed and `fsync`ed, and the
state file is written through a temporary file and `os.replace`, so an interrupted write
cannot corrupt it. A process killed between reserve and resolve leaves an identifiable
`unresolved` attempt rather than a silent gap.

**C17 (L3). Model identity is checked on each individual response, inside the wrapper.** It
was checked after `run_research` returned — but the structured-output retry loop lives
*inside* `run_research`, so by then a second request had already gone out. `LedgeredProvider`
now raises on an absent or unexpected identity before the response can reach the retry loop.
The test for this is the case the authorization names: a wrong model returning invalid JSON
twice reaches the provider exactly **once**.

Production behaviour is untouched: all three fixes live in the experimental wrapper, and
`src/` is unchanged.

## Phase 5A final integration: completing the safeguards (C18-C21)

The L1-L3 fixes were real but incomplete: they were proven on the campaign helpers, not on
the entry point that has to use them. Testing a helper does not establish that `main`
acquires the lock, attributes attempts or validates the campaign. These four corrections
close that gap, and `tests/test_phase4_pilot_integration.py` proves each by calling the real
entry point with synthetic data and mocked providers.

**C18 — the lock is now taken in the entry point, before any budget can be spent.**
Previously `acquire_lock` existed and nothing called it, so two concurrent pilots could each
read the same spent total and both pass the cap check. `main` now opens the campaign, takes
the lock, and holds it through execution and accounting alike; `reserve` and `resolve` refuse
to run without it, so the omission cannot recur silently.

**C19 — every attempt is attributed to an authorized question.** `begin_question` existed and
was never called, so attempts carried a placeholder question id. The pilot now calls it per
question, retries included, and `reserve` rejects both an unattributed attempt and any
question the campaign does not authorize.

**C20 — mock and live campaigns can no longer be confused, and the ledger fails closed.**
A campaign records its `mode`; a live run refuses a mock campaign and a dry run refuses a
live one, so a rehearsal cannot make an authorized batch look partly spent. `open` validates
the recorded id, cap, authorization and question list, and `check_ledger` refuses a missing,
unreadable, duplicated or orphaned ledger rather than assuming nothing was spent. The budget
and unresolved-attempt checks now apply in both modes, so the dry run rehearses the same path
a live run would take. Failure text is sanitized before it is persisted, so a credential in a
provider error cannot reach a committed ledger.

**C21 — outputs are unique in both modes.** Per-question reports are written inside the
campaign under a timestamped name, and the run record likewise, so a rerun can never
overwrite an earlier result. The canonical `pilot_dry_run.json` is still written at its
stable path for readers and tests.

Separately, the Phase 4 pilot now **pins `released_v0_1_4` explicitly** in both its
`PipelineConfig` and its pre-verification retrieval. Phase 5A added a second ranking
strategy, and the frozen Phase 4 rankings were produced by the released one: inheriting a
default would let a later default change silently alter a frozen artifact. Re-verified from
the Phase 5A branch: four reports `complete`, all four matching the frozen rankings, 12/12
excerpts verified each, 4 of 8 requests. The earlier dry-run artifacts are preserved.

No live request was made for any of this.

## Phase 5B targeted corrections (C22-C24)

**C22 — the hybrid was not in the equal pool it was reported in.** Experiment B's stated
guarantee was that all five rankers scored the same 424 candidates. Four did. `rrf_hybrid`
fused two rankings that had already been truncated to depth 20, so its effective candidate set
was the union of two top-20 lists — at most 40 of 424 — and a document outside both could not
be fused in however the fusion scored it. `scored_candidates: 424` was recorded beside it from
the shared pool's length rather than measured on the lists entering the fusion, so the artifact
asserted an equality the code did not have. The reported hybrid latency (≈0.0 ms) was the
fusion step alone and omitted the cost of producing both inputs.

Corrected: fuse the two complete orderings over all 424 documents and truncate afterwards;
assert set and length equality against the shared pool on each fusion input, per question;
report `marginal_fusion_seconds` and `standalone_seconds` separately. Only `rrf_hybrid`
changed — Experiment A and the other four rankers reproduce identically, which the diff
against `benchmarks/phase5b/superseded/` shows rather than assumes. The correction moves the
hybrid up under both graders on both splits; no production default change follows, and the
reserved split remains spent.

**C23 — the annotation sheet disclosed what it was meant to hide.** The first sheet was
verified blind against *ranking* information and passed. It carried a `biological_context`
column copied from the question set whose values included "Expected insufficient by
construction." and "Contradictory evidence for the central down-regulated signature.", which
told a reviewer per row what evidence the question was written to expect. The reviewer
instructions additionally named which ranker each grader favoured and stated how many
questions were built to have no answer.

Corrected: the column is gone, the instructions are neutral, a `question_premise_is_sound`
column lets a reviewer reject a question's framing, and `tests/test_phase5b_annotation.py`
checks each sheet against *every* field of the question record except the question text, so a
field added later cannot quietly reappear. The original sheet and instructions are kept under
`benchmarks/phase5b/superseded/`.

**C24 — "byte-for-byte unchanged" was wrong about three files.** The Phase 5B verification
reported Phase 4 and Phase 5A artifacts byte-for-byte unchanged. Three files in the PR diff
are regenerated: `live/dry_run_campaign/campaign.json`, `live/dry_run_campaign/ledger.jsonl`
and `live/pilot_dry_run.json`. They were rewritten by re-running the mock pilot to verify the
harness fixes, which is what the authorization asked for.

The diff is entirely run-stamp fields — `created_utc`, `started_utc`, `finished_utc`, per-event
`utc`, `pid`, and the timestamped `output_path`. Normalizing those fields makes all three files
identical to their merged-main versions, so no report content, score, verified excerpt, request
count or prompt hash changed. Every other file under `benchmarks/phase4/` and
`benchmarks/phase5a/` is unchanged. The accurate claim is: the frozen evaluation artifacts are
unchanged, and the three mock-campaign artifacts differ only in when and in which process the
dry run was executed.
