# Phase 4 evaluation protocol

What was measured, how, and what each number does and does not mean. Written so the
numbers can be reproduced and argued with. Phase 4 changes nothing in the production
system: the prompt, retrieval, ranking and validation are the released v0.1.4 code.

## The two things being evaluated

They are separate and must not be summed:

- **Track A — the biological prediction.** Does CellGemma's MYC/K562 prediction agree with
  measured perturbation data? This evaluates the model, not PerturbEvidence.
- **Track B and the report audit — the evidence interpretation.** Does PerturbEvidence
  retrieve the right literature and label it correctly? This evaluates the application,
  and it is unaffected by whether the prediction is right.

## Frozen baseline

`baseline.json` records the exact configuration: released commit, prompt version and
template hash, retrieval and embedding configuration, validation behaviour, and the
sha256 of fifteen source and artifact files. Any later run that disagrees with those
hashes is measuring something else.

## Track A — biological consistency

**Reference data.** Replogle 2022 K562 CRISPRi pseudobulk,
DOI `10.25452/figshare.plus.20029387`, CC BY 4.0, figshare file 35780870
(`K562_essential_normalized_bulk_01.h5ad`), md5 `30496767641cd2e660ee6ecb5baee132`,
sha256 `c1ca6456c9c9f1aa2b02c496eb64d1dc3e6a852edbd744d682b8d2c95fd36829`, 79,766,954
bytes. **Not committed.** The md5 check matters: the raw-counts file of the same article
has the same byte size.

**What the values mean.** From the figshare record: "gemgroup Z-normalized pseudo-bulk
expression data for genes expressed at >0.01 UMI per cell". Verified empirically — the 97
core-control rows have a per-gene mean within 0.0195 of zero, so the matrix is
control-centred and in z-units. This was established before any metric was computed,
because it decides which metrics are legitimate.

**Three measured quantities.**

| Quantity | Definition |
|---|---|
| `change_vs_control` | MYC row minus the mean of the 97 core-control rows |
| `mean_shift` | mean over the 2,176 targeting rows: this dataset's own average perturbation response |
| `residual` | `change_vs_control − mean_shift` |

A fourth quantity is easy to confuse with the second and is **not** the same thing:
`cellgemma_baseline_minus_control`, the model's own `max(0, control + mean_delta_global) −
control`. It is clipped at zero, which changes the value on 371 of the 437 genes (the sign
on 7), so it is neither `mean_delta_global` nor the measured mean shift. **The paired
baseline comparison uses this vector**, and `track_a_sensitivity.json` keeps all four
apart.

Rows: 109 non-targeting, of which 97 are flagged `core_control` (a subset, not the same
set). Control rows are pseudobulk and are **not** treated as individual cells.

**What is scored against what.** A signed token predicts a residual against a dataset-wide
mean-shift baseline, so tokens are scored against `residual`. The decoder-free implied
direction is a statement about the untreated control, so it is scored against
`change_vs_control`. Token signs are never silently converted into directions against the
control.

**Metrics used, and metrics deliberately omitted.**

- Used: directional agreement (zero measured values excluded from the denominator and
  counted separately), coverage, precision/recall at k = 10, 25, 50, 100 predefined
  before any result was seen, Spearman rank correlation, and random signed-list baselines
  matched for size and direction composition (1,000 draws, seed 20261216).
- Two kinds of random baseline, kept apart. The frozen one re-draws genes from the
  measurable universe **and** permutes signs, so it varies selection and direction
  together. The sensitivity file adds a **sign-only permutation across the same 437
  genes**, which isolates direction assignment. Neither is a significance test: genes are
  not independent.
- The residual sign distribution is **measured, not assumed** (189 positive, 248 negative),
  so the constant-prediction floor is 0.5675, not 0.5. Nothing here asserts that a
  fixed-sign baseline must score at chance against the residual.
- Omitted, with the reason: **Pearson, MAE and RMSE**, because z-units against
  log1p-normalised decoded values are not a comparable scale. Fabricating magnitudes for
  signed tokens would be the only way to compute them. **No-change baseline correlation**,
  because a constant prediction has no rank correlation.

**Gene mapping.** Symbol join; Ensembl IDs are present in the measured data but CellGemma
ships symbols only, so a verified Ensembl-to-Ensembl mapping does not exist and the
limitation is stated rather than papered over. 8,563 measured genes, 8,559 unique symbols;
`HSPA14` and `TBCE` duplicate and are dropped; 7,629 symbols shared with CellGemma's
18,238; 930 measured symbols absent from CellGemma.

**Statistical care.** Genes are not independent biological replicates. No gene-level
bootstrap interval is reported as a biological confidence interval. The random-list
baselines are a reference distribution, not a significance test.

## Track B — retrieval

**Frozen pool.** 424 unique papers from 21 queries, each capped at 25 results: the
application's own four Europe PMC queries, one conventional keyword query per evaluation
question, and three broader queries. Query strings, retrieval date, result order and
per-paper abstract checksums are in `corpus_manifest.json`. **Abstract text is not
committed**: Europe PMC states copyright holders keep redistribution rights, so the
manifest stores identifiers plus the sha256 of each abstract as retrieved, and
`scripts/phase4_corpus.py` re-fetches them into a local cache.

**Questions.** 14, in `questions.json`, with the development/reserved split written into
the file as the questions were drafted — before any retrieval was run and before any score
was seen. Eight development, six reserved.

**Four ranking systems, one pool.** Europe PMC's own relevance order for that question's
keyword query; Okapi BM25 (k1=1.5, b=0.75) over title and abstract, implemented in
`scripts/phase4_rankers.py` so no package needs pinning; EmbeddingGemma scoring the
question alone; and the released `retrieve_evidence` strategy unchanged. Giving all four
the whole pool separates ranking quality from retrieval coverage, which is reported
separately.

**Relevance labels.** Two steps, kept apart. `paper_facts.tsv` records what each abstract
contains — read by Claude, provisional. `scripts/phase4_relevance.py` applies the rubric's
decision order to those facts, per question, as code. Neither step sees a rank, a score,
or which system retrieved the paper. Graded gain for nDCG was fixed before any metric ran:
direct = 2, contextual = 1, irrelevant = 0.

**What was judged.** Not the whole pool. For each question the judged set is the union of
the four systems' top 12: 30 to 40 candidates per question, 484 question-paper judgments
in all. The other papers in the 424-paper pool were never judged for that question and are
**not** treated as irrelevant.

**One row is not like-for-like.** BM25, the embedder and the full strategy each rank the
whole 424-paper pool. Europe PMC's ordering is only over the papers its own keyword query
returned for that question, at most 25, which it had no opportunity to expand; its recall
is bounded by that subset. Compare the three full-pool rankers with each other, and treat
the Europe PMC row as a reference point rather than a competitor.

**Metrics.** Precision@5 and @12, pooled Recall@5 and @12, nDCG@5 and @12, rank of the
first directly relevant paper, and counts of direct and contextual evidence in the top 12.
**Pooled recall is recall over the judged set defined above.** It is not exhaustive
literature recall.

**The split is spent.** The reserved questions were held out until the code was fixed and
are reported separately. They have now been examined, so these fourteen questions are not
an untouched test set for any future retrieval optimization; that needs a new held-out set
drawn beforehand.

## Report audit

The nine claims of the single recorded report, each against its cited abstract. Labels and
operational definitions are in `annotation_rubric.md`. Quotation verification re-fetched
each cited abstract from Europe PMC, because the committed example has abstracts stripped
by its content policy. Classification metrics (accuracy, macro F1, confusion matrix, per
class) are **not computed**: four auditable evidence labels, two observed classes, one
annotator.

## Provisional versus reviewed

Every label in this phase is provisional and written by an LLM. `*_provisional.tsv` holds
them; `*_template.tsv` holds the same rows with the label blank for a human annotator.
Reviewed results, when they exist, are computed and reported separately and are never
averaged with the provisional ones. **AI self-evaluation is not independent scientific
review**, and no figure here should be presented as one.

## Reproducing

```
python scripts/phase4_baseline.py
python scripts/phase4_track_a.py --dataset <local copy of the figshare file>
python scripts/phase4_corpus.py --out-cache <a directory outside the repository>
python scripts/phase4_rankers.py --cache <that same directory>
python scripts/phase4_relevance.py
```

Track A needs the figshare file, which is not committed; verify its md5 first. The corpus
step calls Europe PMC and so is the one step that cannot be reproduced byte-for-byte: the
live index changes. `corpus_manifest.json` records what was retrieved and when, and the
per-abstract checksums show whether a re-fetch returned the same text. Everything after
the corpus step is deterministic given the cache.
