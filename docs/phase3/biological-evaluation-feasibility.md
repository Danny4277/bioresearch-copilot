# Phase 3: can the MYC/K562 prediction be checked against measured expression?

Status: **feasibility assessment only, 2026-12-15.** No evaluation was run, no metric was
computed against measured data, and no benchmark was built. Everything below is either a
measurement of a file's contents or a statement about what is still unknown.

## Short answer

A suitable public dataset exists, is free and openly licensed, contains the exact
perturbation, and covers every gene in our prediction. But it is **the same data family
CellGemma was fine-tuned on**, so comparing against it is a *training-data consistency
check*, not independent validation. A genuinely independent evaluation needs a dataset
outside CellGemma's training list, and we have not found one yet.

## The candidate dataset

Replogle et al. 2022, *Mapping information-rich genotype-phenotype landscapes with
genome-scale Perturb-seq*, Cell 185(14) — genome-scale CRISPRi Perturb-seq, including
K562.

| | Measured on 2026-12-15 |
|---|---|
| Record | figshare+ `10.25452/figshare.plus.20029387` |
| Licence | **CC BY 4.0** (the figshare record's own licence field) |
| Access | Direct download, no account, no cost |
| Files | 12 `.h5ad` files |
| Pseudobulk, essential set | `K562_essential_normalized_bulk_01.h5ad`, 0.08 GB |
| Pseudobulk, genome-wide | `K562_gwps_normalized_bulk_01.h5ad`, 0.37 GB |
| Single cell | 10.7 GB (essential) and 65.8 GB (genome-wide) per raw/normalized copy |

Only the 0.08 GB pseudobulk file was downloaded, to answer the questions below. It was
not committed to the repository, and no evaluation was run on it.

### What is in it

| Property | Measured value |
|---|---|
| Shape | 2,285 perturbations × 8,563 genes (pseudobulk, one row per perturbation) |
| MYC knockdown present | **Yes**: row `5374_MYC_P1P2_ENSG00000136997` |
| Cells behind that row | 74 after filtering (75 unfiltered) |
| On-target effect recorded | `fold_expr` 0.779 — MYC expression at about 78% of control, i.e. a **partial knockdown** |
| Controls | 109 `non-targeting` pseudobulk rows, 97 of them flagged `core_control`. Each row is one non-targeting perturbation label averaged over its cells, not one cell; the file records no cell counts for these rows |
| Gene identifiers | Ensembl IDs as the index, HGNC-style symbols in `var/gene_name` |
| Value scale | float32, roughly centred (sampled row: mean −0.017, SD 0.227) — a **normalized**, not raw, pseudobulk matrix |

### Compatibility with our prediction

| Question | Measured answer |
|---|---|
| Cell line | K562 — matches |
| Perturbation | CRISPRi knockdown of MYC — matches |
| Gene overlap with CellGemma's 18,238 genes | 7,566 by exact symbol match |
| Measured symbols not matched | 995 (e.g. `AARS` vs `AARS1`) — symbol-version drift; Ensembl IDs are present and would recover many |
| CellGemma genes not measured | 10,672 — the essential-set file covers 8,561 symbols; the genome-wide file covers more |
| The 25 genes in our reference prediction | **25 of 25 are measured** |
| The 507 distinct genes of the full Phase 3 prediction | **437 of 507** measured by exact symbol in the essential-set file |

## Why this is not independent validation

CellGemma's model card lists, under *Perturbation Fine-Tuning Datasets* → *Genetic
Perturbation Screens*:

> Nadig & Replogle Perturb-seq: Genome-scale single-cell CRISPR interference screens
> profiling essential and non-essential gene knockdowns across four cell lines (HepG2,
> Jurkat, K562, and RPE1).

So this dataset belongs to a known CellGemma training-data family, and the `k562` decoder
is the decoder for that dataset. Consequences:

- A comparison is a **training-family consistency check**, which is informative about
  whether our inference pipeline is working, and uninformative about generalization. It
  must be described that way unless independence is established.
- The model card reports held-out splits (*Nadig/Replogle K562, Unseen Perturbation*:
  Pearson Δ 0.45 ± 0.02, against a mean-shift baseline of 0.34 ± 0.01). **It does not say
  which perturbations were held out**, so we cannot tell whether MYC was seen in training
  by the released checkpoint. Until that is established, no claim of held-out
  generalization is defensible.
- Searching for a truly independent MYC/K562 knockdown dataset is an open task. Any
  candidate must be checked against the model card's full training list, which also
  includes LINCS L1000, SciPlex 3, Tahoe-100M, EmeraldBay, Norman CRISPRa, VCC, Parse,
  Dong and TISCH2.

## Other obstacles, before any metric is computed

1. **Unit mismatch.** CellGemma predicts a residual against a dataset-wide mean-shift
   baseline for **one control cell**; the pseudobulk file holds an averaged, normalized
   profile over many cells. The exact definition of the normalized values must be read
   from the paper and reproduced, not assumed.
2. **One cell versus a population.** A fair comparison either predicts for many control
   cells and aggregates, or compares a single-cell prediction against a population
   average and accepts the mismatch as a limitation.
3. **Partial knockdown.** The measured MYC knockdown leaves about 78% of expression. The
   prompt says only "knockdown", with no efficiency, so prediction and measurement are not
   matched on dose.
4. **Shallow sampling.** 74 cells for this perturbation; per-gene estimates are noisy.
5. **Decoder magnitudes are not trusted** (see
   [decoder-direction-caveat.md](../decoder-direction-caveat.md)). A correlation of
   magnitudes would be measuring an untrusted quantity; direction and ranking metrics are
   the meaningful ones until that is resolved.
6. **Prediction length.** The released reference is 25 entries. Phase 3 has since
   produced one naturally terminated prediction for the same cell: 512 entries naming 507
   distinct genes, of which 437 are measured here. That is enough for direction and
   ranking metrics on one cell; it is still one cell and one generation configuration.

## Proposed protocol, if a comparison is approved

To be run only with separate approval, and reported as a consistency check unless the
training/evaluation relationship is established.

1. **Prepare the reference.** Take the MYC row and the `core_control` non-targeting rows
   from the pseudobulk file. Map genes by Ensembl ID, falling back to symbol, and report
   how many genes mapped.
2. **Prepare the prediction.** Use the full-length greedy prediction for control cell 0
   (`benchmarks/phase3/long8192_mps/`), reduced to a unique signed gene set under the
   first-occurrence policy, with the signed token list as the primary output and decoded
   values kept separate.
3. **Metrics**, each reported with the number of genes behind it:
   - Pearson and Spearman correlation on the shared genes;
   - directional agreement (sign of predicted change versus measured change);
   - differential-expression ranking: precision and recall at k for the measured top
     movers, plus rank correlation over the shared set;
   - error in predicted expression change (RMSE, MAE) — only for decoded values, flagged
     as experimental.
4. **Baselines**, computed on the same genes, since a metric without them says nothing:
   - **no-change** (predict zero change);
   - **mean shift** (the dataset-wide average response, which is what the model is asked
     to improve on — the model card's own comparator).
5. **Aggregation.** Report per-gene metrics over the shared gene set, with bootstrap
   confidence intervals over genes, and state the number of cells and replicates behind
   the measured profile.
6. **Negative results are kept.** If the prediction does not beat the mean-shift baseline,
   that is the result.

## What was established, and what was not

**Established by measurement:** the dataset exists, is CC BY 4.0, is free, holds a MYC
CRISPRi row with 74 cells and 109 non-targeting pseudobulk rows (97 flagged
`core_control`), uses Ensembl IDs plus symbols, and measures all 25 genes of our reference
prediction and 437 of the 507 distinct genes of the full Phase 3 prediction.

**Not established:** whether MYC was held out when the released checkpoint was trained;
the exact normalization of the published values; whether any independent (non-training)
K562 MYC knockdown dataset is available; and whether our predictions agree with the
measurements at all — nothing has been compared.
