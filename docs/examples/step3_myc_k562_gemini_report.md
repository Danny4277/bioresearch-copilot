# Research report

**Question:** What does CellGemma's prediction for MYC knockdown in K562 cells suggest about erythroid differentiation and ribosome biogenesis, and how well does published evidence support or contradict it?

**Status:** complete · **Evidence:** limited · **Created:** 2026-12-05T22:03:24+00:00

## Summary

CellGemma predicts that MYC knockdown in K562 cells leads to the upregulation of erythroid differentiation and heme biosynthesis genes (such as +ALAS2, +GYPB, and +HBZ) and the downregulation of ribosome biogenesis and translational factors (including -WDR43, -RRP1B, and -TSR1). Published literature provides direct support for MYC as a transcriptional activator of -DCTPP1, extensive contextual evidence that MYC drives ribosome biogenesis and blocks hematopoietic differentiation, and corroborates ALAS2 as a major erythroid differentiation regulator in K562 cells.

## Experimental context and provenance

| | |
|---|---|
| Perturbation | CRISPRi knockdown of MYC |
| Cell line / cell | K562, control cell index 0 |
| Prediction | precomputed; google/cellgemma-e4b; greedy, max_new_tokens 50 |
| Accelerator / software | Tesla T4; torch 2.14.1+cu130, transformers 5.24.0 |
| Prediction files | `benchmarks/gpu_reference/greedy` at commit `458013840454` |

## Model predictions (CellGemma output, not evidence)

Up: +GYPB +BLVRB +HBZ +ALAS2 +SLC25A37 +CRYM +HEMGN +CPXM1 +LGALS1 +CTSL +PSAP +NENF +UROD

Down: -VIM -WDR43 -RRP1B -TSR1 -PSMG1 -NDUFAF2 -TIMM10 -DCTPP1 -MRPL15 -PPAT -MGST1 -EIF2B3

## Published evidence

### Supports

- MYC directly activates the transcription of DCTPP1, forming a positive feedback loop. [E7] _(predictions: -DCTPP1)_
  - > "Mechanistically, we uncovered a novel DCTPP1-MYC positive feedback loop: MYC transcriptionally activates DCTPP1, while DCTPP1 modulates MYC protein levels, potentially through the Wnt/β-catenin signaling pathway." [E7]
- Ribosome biogenesis and translation programs are well-documented downstream cellular processes driven by MYC signaling. [E4, E10] _(predictions: -WDR43 -RRP1B -TSR1)_
  - > "Moreover, we find that CDK8 cooperates with MYC to sustain the MYC-mediated translational program, as CDK8 depletion induces pronounced transcriptional changes in translation-associated gene sets, reduces ribosome biogenesis, and impairs protein synthesis." [E4]
  - > "Our data reveal a strong correlation between TMEM105 upregulation and the modulation of ribosome biogenesis, a process known to be driven by MYC signaling, which aligns with recent mechanistic evidence in other malignancies." [E10]

### Contextual

- Constitutive MYC overexpression maintains a persistent block in hematopoietic cell differentiation. [E3] _(predictions: +ALAS2 +GYPB +HBZ)_
  - > "Instead, constitutive MYC overexpression from ectopic alleles, which results in a persistent block of differentiation, is necessary for driving and sustaining leukemia-associated phenotypes." [E3]
- ALAS2 functions as a critical regulator and hub gene during erythroid differentiation in K562 cells. [E12] _(predictions: +ALAS2)_
  - > "Network analysis identified five key hub proteins (MYB, ALAS1, ALAS2, FECH, and STAT5B) with the highest interaction scores, among which ALAS2 emerged as a potential major regulator in HQ-exposed K562 cells based on its role in erythroid differentiation." [E12]


## Biological interpretations

- The model's predicted downregulation of ribosome biogenesis factors (-WDR43, -RRP1B, -TSR1) aligns with established biological roles of MYC as an essential master regulator promoting ribosome biogenesis and translational machinery. [E4, E5, E10] _(predictions: -WDR43 -RRP1B -TSR1)_
- The predicted upregulation of erythroid genes (+ALAS2, +GYPB, +HBZ) suggests that MYC knockdown relieves a differentiation block in chronic myeloid leukemia K562 cells, thereby permitting spontaneous or enhanced erythroid maturation. [E2, E3, E12] _(predictions: +ALAS2 +GYPB +HBZ)_
- The downregulation of -DCTPP1 is directly consistent with experimental findings demonstrating that MYC transcriptionally activates DCTPP1 expression. [E7] _(predictions: -DCTPP1)_

## Research hypotheses

- **Partial knockdown of MYC in uninduced K562 cells initiates erythroid maturation via derepression of key heme biosynthesis enzymes such as ALAS2.** [E2, E3, E12] _(predictions: +ALAS2 +HBZ +GYPB)_
  - Rationale: MYC overexpression sustains leukemia-associated differentiation blocks, and CellGemma predicts increases in +ALAS2, +HBZ, and +GYPB upon MYC knockdown.
  - Proposed experiment: Transduce K562 cells with CRISPRi sgRNAs targeting MYC, and measure ALAS2 mRNA and protein levels alongside hemoglobinization assays (e.g., benzidine staining) over a 48 to 96-hour time course.
- **MYC knockdown decreases pre-rRNA processing and ribosome assembly kinetics by repressing nucleolar assembly factors WDR43, TSR1, and RRP1B.** [E4, E10] _(predictions: -WDR43 -RRP1B -TSR1)_
  - Rationale: CellGemma predicts concurrent reduction of -WDR43, -RRP1B, and -TSR1, consistent with MYC's canonical stimulation of ribosome biogenesis pathways.
  - Proposed experiment: Perform quantitative RT-qPCR for WDR43, TSR1, and RRP1B following CRISPRi knockdown of MYC in K562 cells, coupled with northern blotting for ribosomal RNA processing intermediates or polysome profiling.

## Limitations

- Retrieved abstracts do not assess the direct effect of MYC knockdown on specific individual ribosomal factors (-WDR43, -RRP1B, -TSR1) in K562 cells.
- CellGemma predicts single-cell residual shifts rather than whole-population absolute effect sizes, and predicted log-fold changes for several genes are relatively small.
- Some of the evidence on MYC translational programs originates in medulloblastoma, non-small cell lung cancer, or colorectal cancer rather than erythroleukemia/K562 cells.
- The prediction is for a single K562 control cell (index 0) from one greedy CellGemma run (precomputed, Tesla T4); it is a model output, not a measurement.
- The perturbation is a CRISPRi knockdown; findings from knockout or overexpression studies may not transfer.
- Evidence is limited to Europe PMC titles and abstracts retrieved by the stated queries; full texts and unretrieved papers were not considered.
- Excerpts are verified to appear in the cited abstract, but no independent check confirms that each excerpt supports the claim it is attached to.
- No contradicting or inconclusive evidence was reported among the retrieved abstracts; this does not show that none exists.

## Validation

- Excerpts verified: 5/5; items dropped: 0; issues: 0
- Evidence relationships: supports 2, contradicts 0, contextual 2, inconclusive 0

## Generation

- Provider gemini; requested `gemini-3.8-flash`; returned `gemini-3.8-flash`; prompt research-report-v1
- Attempts 1; latency 77.413s; usage prompt_tokens 4687, output_tokens 1572, thinking_tokens 2899, total_tokens 9158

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
