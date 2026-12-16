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

That looks strong until the paired comparison. Of those 437 genes, the token sign simply
**repeats the direction of this dataset's own mean perturbation response on 412**. The
mean shift is exactly zero on 7. The two genuinely differ on **18**, and on those 18 the
prediction is right 12 times and the baseline 6. Overall the prediction gets 325 and the
mean-shift baseline 314.

So the headline figure is carried almost entirely by a baseline that needs no model: "for
each gene, predict the average direction of a CRISPRi perturbation". The prediction's own
contribution is +11 genes out of 437, decided on 18 genes where it disagrees with that
baseline. **This is a training-family consistency check, not independent biological
validation** — CellGemma's training data includes the Nadig & Replogle Perturb-seq K562
CRISPRi family. A direct sanity check confirms the relationship: CellGemma's shipped
mean-delta vector and this dataset's own measured mean shift correlate at Spearman
**0.9752**.

The production 25-entry reference scores 17/25 (0.68) against the residual and 20/25
(0.80) against the control, with 4.9% of random draws at or above it — on 25 genes the
result is not distinguishable from chance.

**Precision and recall at k are poor, and that negative result is preserved.** For the
positive list, P@10 0.20, P@25 0.12, P@50 0.18, P@100 0.18. For the negative list, P@10
0.00, P@25 0.04, P@50 0.06, P@100 0.10. The prediction's ranking does not identify the
genes that actually change most.

### Track B — the production ranking is beaten by its own embedder

Four systems, one frozen 424-paper pool, 14 questions, provisional labels:

| System | P@5 | P@12 | pooled R@12 | nDCG@5 | nDCG@12 |
|---|---|---|---|---|---|
| Europe PMC keyword order | 0.457 | 0.375 | 0.377 | 0.461 | 0.453 |
| BM25 (lexical) | 0.457 | 0.375 | 0.508 | 0.521 | 0.550 |
| EmbeddingGemma on the question | **0.514** | **0.458** | **0.620** | **0.538** | **0.614** |
| PerturbEvidence, full strategy | 0.343 | 0.280 | 0.357 | 0.335 | 0.363 |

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

Two coverage probes against the same public interface return pre-2010 work directly on
point — for example "Ectopic cyclin D1 expression blocks STI571-induced erythroid
differentiation of K562 cells" (2004) and "CTCF regulates growth and erythroid
differentiation of human myeloid leukemia cells" (2005). **The literature is reachable;
the configuration does not reach it.**

The consequence is concrete: **8 of 14 questions have no directly relevant paper anywhere
in the judged pool.** For six of those, abstention was the expected answer and the gap is
correct. For **Q01 — "Does MYC knockdown in K562 cells promote erythroid
differentiation?" — it is not.** That is the central claim of the shipped example report,
and no system can retrieve support for it because the pool contains none.

### The report audit — correct quotes, two wrong labels, one systematic error

**Only one generated report exists in the repository, and it used prompt
`research-report-v1`, not the shipped `research-report-v2`.** The second file in
`data/reports/` is the same generation; the third is a mock dry run with no claims.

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

Accuracy, macro F1, per-class precision/recall and a confusion matrix are **not computed**:
four auditable labels, two observed classes, one annotator. `contradicts` and
`inconclusive` never appear, so two classes are empty.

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

- Whether prompt v2 makes the residual-versus-control error. It cannot be known offline:
  no v2 report exists. [`proposed_live_evaluation.md`](../../benchmarks/phase4/proposed_live_evaluation.md)
  sets out twelve requests, their expected token usage, configuration, cost controls and
  per-question purpose, and **awaits authorization**. No Gemini request was made.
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
- Pooled recall is recall over the judged pool, **not exhaustive literature recall**.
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
probes, 3 abstract re-fetches for quotation checking) and one figshare download verified
against its published md5.
