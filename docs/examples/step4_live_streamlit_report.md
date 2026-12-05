# Research report

**Question:** What does CellGemma's prediction for MYC knockdown in K562 cells suggest about erythroid differentiation and ribosome biogenesis, and how well does published evidence support or contradict it?

**Status:** complete · **Evidence:** limited · **Created:** 2026-12-05T23:39:50+00:00

## Summary

CellGemma predicts that MYC knockdown in K562 cells yields positive residuals for erythroid and heme biosynthetic genes (+GYPB, +BLVRB, +HBZ, +ALAS2, +SLC25A37, +UROD) and negative residuals for factors involved in ribosome biogenesis, RNA processing, and translation (-WDR43, -RRP1B, -TSR1, -MRPL15, -EIF2B3) as well as nucleotide metabolism (-DCTPP1). The literature broadly supports MYC's canonical role in driving ribosome biogenesis and sustaining metabolic targets like DCTPP1, while also establishing that MYC deregulation blocks hematopoietic differentiation and that ALAS2 is a major regulator of K562 erythroid differentiation.

## Experimental context and provenance

| | |
|---|---|
| Perturbation | CRISPRi knockdown of MYC |
| Cell line / cell | K562, control cell index 0 |
| Prediction | precomputed; google/cellgemma-e4b; greedy, max_new_tokens 50 |
| Accelerator / software | Tesla T4; torch 2.14.1+cu130, transformers 5.24.0 |
| Prediction files | `benchmarks/gpu_reference/greedy` at commit `458013840454` |

## Model predictions (CellGemma output, not evidence)

_Token signs are CellGemma's predicted residuals relative to the dataset-wide mean-shift baseline, not necessarily changes relative to the untreated control._

Positive residual (+): +GYPB +BLVRB +HBZ +ALAS2 +SLC25A37 +CRYM +HEMGN +CPXM1 +LGALS1 +CTSL +PSAP +NENF +UROD

Negative residual (−): -VIM -WDR43 -RRP1B -TSR1 -PSMG1 -NDUFAF2 -TIMM10 -DCTPP1 -MRPL15 -PPAT -MGST1 -EIF2B3

## Published evidence

### Supports

- MYC transcriptionally activates DCTPP1, creating an oncogenic feedback loop that promotes pyrimidine metabolism. [E7] _(predictions: -DCTPP1)_
  - > "Mechanistically, we uncovered a novel DCTPP1-MYC positive feedback loop: MYC transcriptionally activates DCTPP1, while DCTPP1 modulates MYC protein levels, potentially through the Wnt/β-catenin signaling pathway." [E7]
- MYC signaling is established as a key driver of ribosome biogenesis and translational programs across cancer models. [E4, E5, E10] _(predictions: -WDR43 -RRP1B -TSR1)_
  - > "Our data reveal a strong correlation between TMEM105 upregulation and the modulation of ribosome biogenesis, a process known to be driven by MYC signaling, which aligns with recent mechanistic evidence in other malignancies." [E10]
  - > "Moreover, we find that CDK8 cooperates with MYC to sustain the MYC-mediated translational program, as CDK8 depletion induces pronounced transcriptional changes in translation-associated gene sets, reduces ribosome biogenesis, and impairs protein synthesis." [E4]
  - > "Our study demonstrated that NOP56/MYC forms a positive feedback loop that enhances ribosome biogenesis and drives the progression of NSLSC, positioning NOP56 a promising therapeutic target for this malignancy." [E5]

### Contextual

- Sustained MYC overexpression enforces a differentiation block during hematopoietic/myeloid development. [E3]
  - > "Instead, constitutive MYC overexpression from ectopic alleles, which results in a persistent block of differentiation, is necessary for driving and sustaining leukemia-associated phenotypes." [E3]
- ALAS2 is a major hub and essential regulator of erythroid differentiation and hemoglobin synthesis in K562 cells. [E12] _(predictions: +ALAS2)_
  - > "Network analysis identified five key hub proteins (MYB, ALAS1, ALAS2, FECH, and STAT5B) with the highest interaction scores, among which ALAS2 emerged as a potential major regulator in HQ-exposed K562 cells based on its role in erythroid differentiation." [E12]
- MYC interacts with PELO to regulate KLF10 expression during erythroid differentiation in K562 cells. [E2]
  - > "Mechanistically, PELO could regulate the expression of KLF10 through interaction with MYC." [E2]


## Biological interpretations

- The model's prediction of negative residuals for ribosome biogenesis factors (-WDR43, -RRP1B, -TSR1) and nucleotide metabolism genes (-DCTPP1) aligns with published evidence demonstrating that MYC actively promotes ribosome biogenesis and transcriptionally drives DCTPP1. [E4, E5, E7, E10] _(predictions: -WDR43 -RRP1B -TSR1 -DCTPP1)_
- The positive residuals predicted for erythroid markers (+GYPB, +HBZ, +ALAS2, +SLC25A37) suggest that MYC knockdown in K562 cells relieves a differentiation block, allowing cells to activate terminal erythroid programs characterized by ALAS2 and hemoglobin gene expression. [E2, E3, E12] _(predictions: +GYPB +HBZ +ALAS2 +SLC25A37)_

## Research hypotheses

- **CRISPRi knockdown of MYC in K562 cells downregulates pre-rRNA processing and ribosome assembly factors including WDR43, RRP1B, and TSR1 below mean-shift baseline levels.** [E4, E5, E10] _(predictions: -WDR43 -RRP1B -TSR1)_
  - Rationale: CellGemma predicts strong negative residuals for -WDR43, -RRP1B, and -TSR1, consistent with literature describing MYC as an obligate regulator of ribosome biogenesis.
  - Proposed experiment: Perform CRISPRi targeting MYC in K562 cells followed by RT-qPCR and polysome profiling to quantify transcripts and ribosomal processing intermediates of WDR43, RRP1B, and TSR1.
- **MYC depletion induces spontaneous erythroid maturation in K562 cells by upregulating ALAS2, GYPB, and HBZ expression in the absence of exogenous inducers such as hemin.** [E2, E3, E12] _(predictions: +ALAS2 +GYPB +HBZ)_
  - Rationale: MYC overexpression is known to block hematopoietic differentiation, and CellGemma predicts high positive residuals for terminal erythroid markers (+ALAS2, +GYPB, +HBZ).
  - Proposed experiment: Transduce K562 cells with dCas9-KRAB and MYC sgRNAs, assess benzidine staining for hemoglobin synthesis, and measure ALAS2 and HBZ protein levels by Western blot and flow cytometry.

## Limitations

- CellGemma's predicted signs denote residual shifts relative to a dataset-wide mean perturbation response, not direct fold-changes relative to untreated control cells.
- Predictions are evaluated from a single control cell (index 0) and model run, which may not capture single-cell stochastic variability.
- None of the retrieved abstracts report transcriptome-wide profiling specifically from MYC knockdown in K562 cells, limiting direct benchmarking of specific gene residuals (e.g., +BLVRB, +CRYM, -PSMG1, -NDUFAF2).
- Evidence regarding MYC-mediated ribosome biogenesis comes predominantly from non-erythroid cancer types (medulloblastoma, NSCLC, colorectal cancer).
- The prediction is for a single K562 control cell (index 0) from one greedy CellGemma run (precomputed, Tesla T4); it is a model output, not a measurement.
- The perturbation is a CRISPRi knockdown; findings from knockout or overexpression studies may not transfer.
- Evidence is limited to Europe PMC titles and abstracts retrieved by the stated queries; full texts and unretrieved papers were not considered.
- Excerpts are verified to appear in the cited abstract, but no independent check confirms that each excerpt supports the claim it is attached to.
- Evidence relationship labels (supports, contradicts, contextual, inconclusive) are the LLM's judgment and are not independently verified.
- Decoded expression values are experimental. Reproducing the official notebook's k562 decoder, every decoded residual has the opposite sign to its CellGemma token, which suggests a possible direction-encoding issue that has not been confirmed. Decoded LFC values (change vs the untreated control) also include the dataset-wide mean shift, so their sign can legitimately differ from a token. Reports use the signed tokens and ranks only; decoded values were not given to the LLM.
- No contradicting or inconclusive evidence was reported among the retrieved abstracts; this does not show that none exists.

## Validation

- Excerpts verified: 7/7; items dropped: 0; issues: 0
- Evidence relationships: supports 2, contradicts 0, contextual 3, inconclusive 0

## Generation

- Provider gemini; requested `gemini-3.8-flash`; returned `gemini-3.8-flash`; prompt research-report-v2
- Attempts 1; latency 64.083s; usage prompt_tokens 4660, output_tokens 1814, thinking_tokens 2195, total_tokens 8669

## References (retrieved evidence)

- [E1] Zhang H et al. (2026). Insights from pooled CRISPRi single-cell screens in K562 cells reveal gene functions, regulatory networks, and highlight opportunities and limitations. BMC genomics. PMID:41826830. https://europepmc.org/article/MED/41826830 (score 0.525)
- [E2] Hao J et al. (2024). PELO regulates erythroid differentiation through interaction with MYC to upregulate KLF10. The FEBS journal. PMID:39206622. https://europepmc.org/article/MED/39206622 (score 0.519)
- [E3] Stokes N et al. (2026). Sustained MYC overexpression drives myeloid differentiation block and acquisition of leukemic phenotypes. Experimental hematology. PMID:41796634. https://europepmc.org/article/MED/41796634 (score 0.481)
- [E4] Wang D et al. (2025). Transcriptional regulation of protein synthesis by mediator kinase represents a therapeutic vulnerability in MYC-driven medulloblastoma. Nature communications. PMID:41402279. https://europepmc.org/article/MED/41402279 (score 0.462)
- [E5] Zhu C et al. (2026). A DNA Methylation-Dependent NOP56/MYC Positive Feedback Loop Promotes the Proliferation and Migration of Non-Small Cell Lung Cancer Through Regulating Ribosome Biogenesis. Cancers. PMID:41827688. https://europepmc.org/article/MED/41827688 (score 0.458)
- [E6] Kalyan Sundaram R et al. (2026). MYC and AP-1 oncogenes cooperatively bind enhancers to rewire transcription. NAR cancer. PMID:41970279. https://europepmc.org/article/MED/41970279 (score 0.447)
- [E7] Li J et al. (2026). Oncogenic DCTPP1/MYC feedback loop rewires pyrimidine metabolism to drive hepatocellular carcinoma. Functional & integrative genomics. PMID:42062634. https://europepmc.org/article/MED/42062634 (score 0.440)
- [E8] Wu X et al. (2026). ILF3 regulates erythroid differentiation: A single-cell transcriptomic analysis and cellular experiment. PloS one. PMID:42691027. https://europepmc.org/article/MED/42691027 (score 0.437)
- [E9] Lu D et al. (2025). MAZ regulates fetal hemoglobin repression by activating MYB transcription. Scientific reports. PMID:41331317. https://europepmc.org/article/MED/41331317 (score 0.433)
- [E10] Rezaenasab A et al. (2026). TMEM105 upregulation promotes colorectal cancer malignancy: a novel prognostic biomarker potentially linked to the MYC-Ribosome biogenesis axis. Cancer cell international. PMID:41514470. https://europepmc.org/article/MED/41514470 (score 0.429)
- [E11] Podszywałow-Bartnicka P et al. (2026). Transcriptional readthrough precedes alternative splicing programs triggered in CML cells by imatinib. Science advances. PMID:41860998. https://europepmc.org/article/MED/41860998 (score 0.421)
- [E12] Yu C et al. (2025). Transcriptomics and proteomics reveals the potential mechanisms of hydroquinone-inhibited erythroid differentiation in K562 cells. Toxicology research. PMID:40697400. https://europepmc.org/article/MED/40697400 (score 0.410)
