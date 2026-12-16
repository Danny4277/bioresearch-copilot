# Phase 4 — quantitative scientific evaluation

Branch `phase4-scientific-evaluation`, from the released v0.1.4 commit
`fdddd70617f4e68d48b3cb037efe771ceaca0c11`. Nothing in the production app changed: the
prompt, retrieval, ranking and validation are the released code, and the original
prediction artifacts are untouched. The protocol and metric definitions are in
[`benchmarks/phase4/protocol.md`](../../benchmarks/phase4/protocol.md).

Findings are separated by how much they are worth. Read the headings.

---

## Measured

These come from data, with the method fixed before the numbers were seen.

### Track A — the prediction agrees with measured data, but so does a trivial baseline

Against Replogle 2022 K562 CRISPRi pseudobulk (CC BY 4.0, md5-verified, not committed),
the full-length 507-gene prediction gets the direction right on **325 of 437 measurable
genes (74.4%)** when scored against the residual, and **375 of 437 (85.8%)** when scored
against the change versus untreated control. A random signed list matched for size and
direction composition scores 0.5047 [0.4668, 0.5424] over 1,000 draws, and **0 of 1,000
draws reach 74.4%**.

That looks strong until the paired comparison. The baseline it is compared against is
**CellGemma's own clipped baseline-minus-control vector**, `max(0, control +
mean_delta_global) − control` — not this dataset's measured mean shift, and not the raw
`mean_delta_global` either (the floor at zero changes the value on **371 of the 437
genes**, though it changes the sign on only 7, and the two correlate at Spearman 0.998).
Four distinct quantities are involved and are kept apart in
[`track_a_sensitivity.json`](../../benchmarks/phase4/track_a_sensitivity.json): the
measured change against control, the measured mean shift over this dataset's 2,176
targeting rows, the measured residual, and that CellGemma vector.

Against that vector, the token sign simply **repeats its direction on 412 of 437 genes**.
The vector has no direction (exactly zero) on 7. The two genuinely differ on **18**.
Overall the prediction gets 325 and the vector 314, and the **net +11 decomposes
exactly**: +6 from the 18 opposite-direction cases (prediction right 12, vector right 6,
and exactly one must be right on each) and +5 from the 7 cases where the vector declines
to answer and the prediction happens to be right. So the model's advantage over its own
shipped baseline is six genes of genuine disagreement plus five of abstention.

So the headline figure is carried almost entirely by a vector the model already ships.
**This is a training-family consistency check, not independent biological validation** — CellGemma's training data includes the Nadig & Replogle Perturb-seq K562
CRISPRi family. A direct sanity check confirms the relationship: CellGemma's shipped
mean-delta vector and this dataset's own measured mean shift correlate at Spearman
**0.9752**.

The production 25-entry reference scores 17/25 (0.68) against the residual and 20/25
(0.80) against the control, with 4.9% of random draws at or above it — on 25 genes the
result is not distinguishable from chance.

Three sensitivity checks, all additive to the frozen results:

- **Sign permutation on the same 437 genes.** The frozen random baseline re-draws genes
  *and* permutes signs, mixing gene selection with direction assignment. Permuting signs
  alone across the same genes gives 0.5083 mean with **0 of 1,000 draws at or above the
  observed 0.7437**. The prediction does attach its signs to the right genes.
- **A constant baseline is not 0.5.** The measured residual signs are **189 positive to 248
  negative**, so predicting "down" for everything scores **0.5675**. A residual that
  averages to zero over perturbations for a gene does not imply balanced residual signs
  over genes for one perturbation, and nothing here should be read as saying a fixed-sign
  baseline must score at chance.
- **Leave-MYC-out.** The MYC row is one of the 2,176 targeting rows that define the
  measured mean shift, so it contributes to its own baseline. Recomputing without it moves
  the mean shift by at most 0.000677, **flips no residual sign**, and leaves the figure at
  325/437 (0.7437).

**Precision and recall at k are poor, and that negative result is preserved.** For the
positive list, P@10 0.20, P@25 0.12, P@50 0.18, P@100 0.18. For the negative list, P@10
0.00, P@25 0.04, P@50 0.06, P@100 0.10. The prediction's ranking does not identify the
genes that actually change most.

### Track B — the production ranking is beaten by its own embedder

Four systems ranking one frozen 424-paper pool, 14 questions, provisional labels. **Not
all 424 papers were judged**: judgments were pooled to each question's union of the four
systems' top 12, which is 30 to 40 candidates per
question and 484 question-paper judgments in total. Unjudged papers are **not** assumed
irrelevant, and pooled recall is recall over that judged set only.

| System | P@5 | P@12 | pooled R@12 | nDCG@5 | nDCG@12 |
|---|---|---|---|---|---|
| Europe PMC keyword order* | 0.457 | 0.375 | 0.377 | 0.461 | 0.453 |
| BM25 (lexical) | 0.457 | 0.375 | 0.508 | 0.521 | 0.550 |
| EmbeddingGemma on the question | **0.514** | **0.458** | **0.620** | **0.538** | **0.614** |
| PerturbEvidence, full strategy | 0.343 | 0.280 | 0.357 | 0.335 | 0.363 |

\* **Not a like-for-like row.** Europe PMC's ordering covers only the papers its own
keyword query returned for that question (25 at most), whereas BM25, the embedder and the
full strategy each score the whole 424-paper pool. Europe PMC is scored on a narrower
candidate set it had no chance to expand, and its recall in particular is bounded by that
subset. The like-for-like comparison is among the three rankers that saw the same pool.

The full strategy ranks **last on every metric overall**, below the plain embedding
similarity it is built on, below BM25 and below Europe PMC's own ordering. The reserved
split agrees on the part that matters: it is last there on P@5 (0.367), P@12 (0.292) and
nDCG@5 (0.372), and it stays well below BM25 and the embedder on every measure. Against
Europe PMC's own ordering on the reserved split it is narrowly ahead on pooled R@12 (0.402
against 0.347) and on nDCG@12 (0.411 against 0.407) — it surfaces slightly more of the
judged pool while putting less of it near the top. The deficit against BM25 and against
its own embedder is not an artifact of tuning on the development questions.

The likely cause is in the released design, not a bug: the strategy spends its twelve
slots on six ranking texts — question, context, two neutral gene texts and two *contrary*
probes — and gives each one a slot before filling by score. Half the slots are spent on
probes for contradicting evidence and on gene-list texts rather than on the question. That
buys diversity and costs precision. **Phase 4 does not change it**; this is a measurement,
and fixing it is optimization.

### Track B — the pool has a recency gap produced by the configuration

318 of 424 pooled papers are from 2026; three are older than 2022. The application's
queries pass no sort parameter and take 25 results, so Europe PMC's default ordering
dominates.

Six records carry publication year **2027**. Each was checked against Europe PMC's own date
fields and they are **legitimate future issue dates, not metadata errors**: all six were
first published online between September and November 2026 and assigned to a 2027 journal
issue (five to a January 2027 volume-one issue, one to a March 2027 print issue). Europe
PMC's `pubYear` follows the issue year, so the 2027 bucket should be read as 2026
online-first. It does not change the skew.

Two coverage probes against the same public interface return pre-2010 work directly on
point — for example "Ectopic cyclin D1 expression blocks STI571-induced erythroid
differentiation of K562 cells" (2004) and "CTCF regulates growth and erythroid
differentiation of human myeloid leukemia cells" (2005). **The literature is reachable;
the configuration does not reach it.**

The consequence is concrete: **8 of 14 questions have no directly relevant paper among the
candidates judged for them.** For six of those, abstention was the expected answer and the
gap is correct. For **Q01 — "Does MYC knockdown in K562 cells promote erythroid
differentiation?" — it is not.** That is the central claim of the shipped example report,
and none of the 32 candidates judged for Q01 directly tests it.

Three limits on how far that goes. Q01's 32 judged candidates are the union of the four
systems' top 12, not the 424-paper pool, so the finding is that **no system surfaced a
directly relevant paper into its top 12** — not that the pool contains none. The other 392
papers were never judged and cannot be assumed irrelevant. The coverage probes show that
**related** older work on MYC, K562 and differentiation is reachable through the same public
interface; they do **not** establish that a paper giving direct experimental support for Q01
exists, and no probe result was judged. Whether such a paper exists is a question for a
domain reader, listed below.

### The report audit — correct quotes, two wrong labels, one systematic error

**Two generated reports exist, one per prompt version.** In the repository there is one,
and it used `research-report-v1` (the second file in `data/reports/` is the same
generation; the third is a mock dry run with no claims). A read-only search of local
directories then recovered a **`research-report-v2`** report, exported on 2026-12-05 to
`~/Downloads` — a distinct generation, now committed as
[`recovered/report_v2_20261205T231717Z.md`](../../benchmarks/phase4/recovered/report_v2_20261205T231717Z.md)
with its provenance and audit in
[`v2_report_recovery.json`](../../benchmarks/phase4/v2_report_recovery.json).

Phase 4 first said v2 had no recorded output and could not be audited offline. **The
repository statement was right; the inference was wrong.** Absence from the released
repository did not establish that none was ever generated.

Of its nine claims:

- **Quotation verification 5 of 5**, re-checked independently against abstracts re-fetched
  from Europe PMC. The application's own validation block agrees.
- **Claim-to-citation relevance 9 of 9**: every citation is about the right subject.
- **Evidence labels: 2 of 4 agree with review.** C1 (MYC activates DCTPP1, from a
  hepatocellular carcinoma paper) and C2 (ribosome biogenesis, cited to a CDK8-depletion
  study and a colorectal correlation) are labelled `supports` and should be `contextual`.
  The repository's own 2026-12-05 annotation already flagged C2; this audit confirms it
  and finds C1 as well.
- **Biological context mismatch in 6 of 9 claims**: citations from liver, lung, colorectal
  and overexpression contexts carried into a K562 knockdown claim. The report's own
  limitations list names the ribosome-factor gap but not the erythroid one, which is its
  central claim.
- **Residual confused with change against the untreated control in 5 of 9 claims.** Every
  claim that reads a token sign as "upregulation" or "downregulation" makes this error.
  Token signs are residuals against a dataset-wide mean-shift baseline.
- **Unsupported magnitude claims: 0 of 9.** No claim calls a residual large or strong.

A nuance worth stating: for the seven genes this report reasons about, Track A finds the
direction against the untreated control agrees 7/7 and against the residual 6/7 (TSR1
fails). The residual-versus-control error is real and does not, on this dataset, change
the conclusion for these particular genes — but seven genes the report chose are not a test
set.

Of the recovered v2 report's eight claims, the picture is better in one specific way and
unchanged in others:

- **Residual versus control: 0 of 8.** v2 states "positive residual" and "negative
  residual" throughout, carries the caveat that token signs are "not necessarily changes
  relative to the untreated control", and hedges its interpretations with "relative to the
  average perturbation response". This is the error v1 made in 5 of 9 claims, and the
  shipped prompt does not make it here. One generation is evidence, not a property of the
  prompt.
- **Unsupported magnitude: 0 of 8** — but see the correction below.
- **Biological context mismatch: 3 of 8.** The DCTPP1, ribosome-biogenesis and
  differentiation-block claims still carry liver, medulloblastoma, colorectal and
  overexpression evidence into a K562 knockdown claim. v2's limitations name this more
  fully than v1's did.
- **Evidence labels: 1 of 4 grouped items agrees with review.** The ribosome-biogenesis
  item is still labelled `supports` on a CDK8-depletion study and a colorectal
  correlation. The differentiation-block item is worse: it groups an overexpression paper
  under `supports` while quoting that paper's own words calling the block "transient and
  reversible" and "insufficient for leukemogenesis".
- **Quotation verification 6 of 6**, re-checked independently.
- v2 did **not abstain** on the central erythroid claim, the one Track B found has no
  directly relevant paper among its judged candidates.

**A correction to an earlier statement of mine:** omitting decoded values from prompt v2
does *not* make unsupported magnitude claims structurally impossible. A model can invent
magnitude language from a bare gene list or carry it in from a quoted abstract — this
report's own E10 excerpt contains "strong correlation". Zero magnitude claims here is a
measured outcome of one generation, not a guarantee.

Accuracy, macro F1, per-class precision/recall and a confusion matrix are **not computed**
for either prompt: four auditable grouped labels each, two observed classes, one annotator.
`contradicts` and `inconclusive` never appear in either, so two classes are empty.

---

## Provisional

Every relevance label (484 question–paper judgments) and every claim label above was
written by Claude reading titles and abstracts against
[`annotation_rubric.md`](../../benchmarks/phase4/annotation_rubric.md), then mapped to a
label by documented per-question rules. **These are not independent expert ground truth,
and AI self-evaluation is not independent scientific review.** Blank templates for a human
annotator are committed beside them (`relevance_template.tsv`, `claim_template.tsv`).
Reviewed results will be computed and reported separately and never averaged with these.

The provisional labels are strong enough to support the ordering of the four retrieval
systems — the gap between the full strategy and its own embedder is large and holds on the
reserved split — and too weak to support any single absolute figure.

**The reserved split has now been spent.** It was held out until the evaluation code was
fixed, and reporting it separately above is what it was for. It is no longer an untouched
test set, and these fourteen questions must not be reused to judge any future retrieval
optimization. A later optimization needs a new held-out set, drawn before the change.

---

## Human review required

1. **484 relevance judgments** (`relevance_template.tsv`), or a sample stratified by
   question. The four-system ordering is the thing to check first.
2. **9 claim labels** (`claim_template.tsv`), particularly whether C1 and C2 really are
   `contextual`.
3. **A second annotator on any subset**, so agreement can be reported. With one annotator
   no kappa is computed, by rubric.
4. **Whether Q01's gap is real** — whether a domain reader knows work that directly tests
   MYC knockdown and erythroid differentiation in K562 that these queries miss.

---

## Hypotheses

- The full strategy's deficit is caused by spending slots on contrary probes and gene-list
  texts rather than on the question. Testable without any change to production: score the
  same pool with the question text alone given all twelve slots. That is what the
  `embeddinggemma_question` row already is, which is suggestive but not a controlled
  ablation of the diversity pass alone.
- The recency skew would narrow if the queries were date-stratified or sorted by citation
  count. Untested; changing the queries is out of scope here.

---

## Unresolved

- Whether prompt v2 reliably avoids the residual-versus-control error. One recovered
  generation got it right in all eight claims; one generation does not settle it.
- Whether v2 abstains when there is nothing to cite. Both recorded generations answer the
  same single question, so abstention is the one behaviour the offline audit cannot reach
  — and it is where the central claim fails.
  [`proposed_live_evaluation.md`](../../benchmarks/phase4/proposed_live_evaluation.md) now
  stages this: a four-report pilot covering direct evidence, contextual evidence,
  residual/control framing and abstention, capped at 8 API requests, then the remaining
  eight only after review. It uses the recovered report's **real** usage (4,660 input /
  1,881 output / 1,948 thinking) in place of the earlier estimate, which was about five
  times too high. It **awaits authorization**; no Gemini request was made, and it stops
  outright if zero-cost execution cannot be established.
- Whether the prediction's 18 disagreements with the mean-shift baseline are signal. Twelve
  of eighteen correct is not distinguishable from chance at that count.
- Whether agreement with this dataset generalizes at all. It cannot be tested against the
  training family.

---

## Limitations

- Agreement with CellGemma's training-data family **does not demonstrate generalization**.
- The decoder is **not biologically validated**. No decoded value has been compared with
  measured expression; Track A scores token directions, not magnitudes.
- Pearson, MAE and RMSE are omitted because z-units and log1p-normalised decoded values are
  not a comparable scale. Computing them would require fabricating magnitudes for signed
  tokens.
- Pooled recall is recall over the judged pool — each question's union of the four
  systems' top 12, 30 to 40 candidates — and is **not exhaustive literature recall**.
  Unjudged papers are not counted as irrelevant; they are unjudged.
- Europe PMC's ordering was scored only over its own returned subset, so its row is not
  directly comparable with the three rankers that saw the whole pool.
- Genes are not independent biological replicates. No gene-level bootstrap interval is
  reported as a biological confidence interval.
- The gene mapping is by symbol. Ensembl IDs exist in the measured data but CellGemma
  ships symbols only, so no verified ID-to-ID mapping was possible; 930 measured symbols
  are absent from CellGemma's 18,238 and two duplicate symbols were dropped.
- **No claim is made that PerturbEvidence improves researcher productivity.** No
  researcher-facing evaluation was conducted, and none is proposed here.
- One generated report, one annotator, 14 questions. This is a pilot.

## Cost

**$0.** No Gemini request, no billing, no CUDA or TPU run, no new prediction. The only
network traffic was Europe PMC's free public interface (21 frozen-pool queries, 3 coverage
probes, 3 abstract re-fetches for v1 quotation checking, 6 further re-fetches for the v2
report's excerpts, and 6 single-record date lookups for the 2027 check) and one figshare
download verified against its published md5. The recovered v2 report was read from disk;
it was generated in December 2026, not now.

---

# Phase 4C — deferred, not completed

**No live evaluation of prompt v2 has been performed.** Stage 1 was authorized, is blocked
on unverified credentials, billing and project quota, and is **deferred**. Stage 1 was approved on the condition that
zero-cost execution be verified first. It could not be, so under that condition no request
was made. Two blockers, with evidence in `benchmarks/phase4/live/preflight.json`:

1. **No credential is reachable from the session.** Neither environment variable the app
   accepts is set, there is no `.streamlit/secrets.toml` or `.env`, and no shell profile
   sets either. Only presence was tested; no value was read. Setting a key is the project
   owner's step.
2. **Billing status and real quota cannot be verified from here.** Both live in the owner's
   AI Studio / Cloud console. Google's own rate-limits page says limits are per project and
   must be read in AI Studio, so there is no documentation answer to substitute.

What the preflight did establish, from official documentation on 2026-12-16:
`gemini-3.8-flash` is current, and its free tier is free of charge for input and output.
Paid standard rates double on 2027-01-01 — paid tiers only, but two weeks away and worth
knowing before anyone reads today's paid figures as current.

Forum reports of roughly 5 RPM / 250K TPM / 20 RPD, and of 429s against apparently spare
quota, are recorded as context and **not** as this project's limits. They are
user-observed, mutually inconsistent and unconfirmed by Google.

## What was finished instead

**The harness is built and verified — after a correction.** The first dry run was reported
here as four completed reports. It was not: every report had status `llm_error`, because
`MockLLMProvider()` had no configured responses and the pipeline caught the error and
returned a failed report. Retrieval runs before generation, so the ranking check genuinely
passed, and the counter genuinely incremented, which is why the failure read as a success.
Generation and structured-output validation were never exercised. The failed artifact is
kept as `live/pilot_dry_run_FAILED_20261216.json`; `corrections.md` C12 records it.

With a deterministic, schema-valid mock fixture the corrected dry run gives **four
`complete` reports, 12/12 excerpts verified each**, four requests against a cap of eight,
and all four frozen rankings verified **before** the first provider call. Mock outputs are
engineering verification fixtures, not scientific evaluation results: they say the harness
works and nothing at all about prompt v2.

The harness now fails closed — it stops on `llm_error` or `invalid_output`, stops on an
absent or unexpected returned model identity, persists accounting after every question,
refuses to overwrite a previous live run, and refuses to start without the owner's recorded
confirmation plus a check that the installed SDK really honours `attempts=1`. That
confirmation is an attestation, not a verification: the project's billing configuration is
not reachable from the script.

Requests are counted at the provider boundary by wrapping `generate_json`, checked before
each call, not inferred from the report count. The SDK's own retries were already pinned off
in released production code, so one call is one outbound request; the provider's
transient-error retry loop is set to zero for the pilot. With the released `max_attempts =
2`, four reports cost at most eight requests — the cap exactly, with no untracked request
possible. The dry run proves the plumbing and the caps; it proves nothing about report
content, because the mock wrote it.

**The v2 evidence labels are reconciled on two axes.** The earlier artifact said both "1 of
4 agreement" and that the DCTPP1 item was "reasonably supports", which read as a
contradiction because the two judged different things. Separating them resolves it, and the
result is worse than either figure suggested:

| Item | Predictions | Generated | Mechanism | Prediction-specific | Reviewed |
|---|---|---|---|---|---|
| E7 DCTPP1 feedback loop | −DCTPP1 | supports | **supports** | contextual | supports for the mechanism, contextual for the prediction |
| E4+E10 ribosome biogenesis | −WDR43 −RRP1B −TSR1 −MRPL15 | supports | **contextual** | contextual | contextual |
| E2+E3 differentiation block | +ALAS2 +HBZ +GYPB | supports | **inconclusive** | contextual | inconclusive |
| E12 ALAS2 hub in K562 | +ALAS2 | contextual | supports | contextual | contextual |

One of four labels is right as written; two of four citations establish the general
mechanism they are cited for; **none of the four gives direct support for the specific
MYC/K562 prediction**. The DCTPP1 item earns its label on the mechanism axis, and the claim
scopes itself honestly to carcinoma cells — that is good practice, and it still does not
make the item evidence for this cell.

The deeper problem is not cell-context transfer. Items 2 and 3 cite papers that do not
establish even the general claim attached to them: one depletes CDK8 rather than MYC, one
asserts the mechanism is "known", and the third quotes a study calling the differentiation
block "transient and reversible" while labelling the item `supports`. Still provisional:
four items, one annotator, `contradicts` never observed, so no classification metric.

The rubric and the annotation sheets now carry the distinction as two scored fields, and the
claims sheet covers both prompt versions — 13 rows, labelled by `report` and
`prompt_version`.

Prioritized Phase 5 recommendations are in `phase5_recommendations.md`. The first is not a
retrieval change: **the reserved split is spent, so new questions must be written and frozen
before any retrieval change is measured.**
