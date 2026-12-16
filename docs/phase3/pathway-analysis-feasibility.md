# Phase 3: can these predictions support gene-set analysis later?

Status: **assessment only, 2026-12-15.** No pathway or enrichment code was written, and
none is authorized yet.

## What a CellGemma prediction actually is

Three different objects come out of the pipeline, and they support different methods.
Treating them as interchangeable is the main risk in any future pathway work.

| Representation | What it is | Trustworthy? |
|---|---|---|
| **Signed gene list** | `+GENE` / `-GENE` tokens, direction only | The primary output. Direction is the model's actual prediction. |
| **Ranked signed list** | The same tokens in generation order, "strongest first" per the prompt | Order is meaningful as a *ranking claim*, but it has never been validated, and the output alternates `+`/`−`, so the printed position is not a within-direction rank. |
| **Decoded expression values** | Residuals, predicted expression and LFC from the k562 decoder | **Not trusted.** All 25 residuals of the truncated reference disagree in sign with their tokens. In a full-length prediction the top of each list agrees and the bottom quarter disagrees entirely, and no magnitude has been compared with measurements; see [findings.md](findings.md). |

## Which methods each representation supports

### 1. Signed gene list, no magnitudes → over-representation analysis (ORA)

A hypergeometric or Fisher test of the predicted up-set and down-set against gene sets,
run **separately per direction**.

- **Gene universe:** this is the decision that makes or breaks the result. The correct
  universe is the genes CellGemma could have emitted for this decoder — the 18,238-gene
  vocabulary of `genes.npy` — not "all human genes" and not the gene sets' own union.
  Using the wrong universe inflates significance.
- **Unique gene sets:** a generated list can repeat a gene (the Phase 3 full-length
  prediction has 512 entries but 507 distinct genes). ORA takes sets, so reduce each
  direction to unique genes under a stated policy, and record how many repeats were
  removed.
- **Set size matters:** a 25-gene list has almost no power. The one full-length
  prediction Phase 3 produced has about 250 distinct genes per direction, which is
  usable for ORA but is one cell and one configuration.
- **Multiple testing:** Benjamini–Hochberg across all tested sets, reported with the
  number of sets tested.
- **Caveat that must travel with the result:** the genes are residuals against a
  dataset-wide mean shift, so enrichment describes the *perturbation-specific* deviation,
  not the cell's absolute response to knockdown.

### 2. Ranked list → rank-based enrichment (GSEA-style, or fgsea)

Uses the whole ranking instead of a cut-off.

- Needs **one ranking statistic per gene**. Token order gives only a within-direction
  rank, so a ranking statistic has to be constructed, e.g. signed reciprocal rank. That is
  a modelling choice, and the result depends on it.
- The alternating `+`/`−` output means a naive "position in the output" statistic
  conflates the two directions. Positions must be recomputed within each direction.
- Rank-based methods assume the ranking is meaningful throughout. We have no evidence
  that CellGemma's ordering is calibrated beyond the top of the list; the measured
  deterioration of decoder sign agreement toward the bottom of long lists is a reason for
  caution about the tail, though it is a property of the decoder, not of the tokens.

### 3. Decoded values → anything quantitative

Not supportable today. Any method that consumes effect sizes (GSVA, ssGSEA, weighted
enrichment, pathway-activity scoring) would be consuming numbers whose sign currently
disagrees with the model's own tokens, and whose magnitudes have never been compared with
measured expression. **Not until the decoder question is settled and magnitudes are
validated against measured data.**

## How the decoder limitations change interpretation

- Direction-based enrichment of the **token** lists is unaffected by the decoder problem:
  it does not use decoded numbers at all. This is the only pathway route currently
  defensible.
- Any enrichment computed from decoded residuals would, with today's reference run, point
  in the *opposite* direction to the tokens for every gene — so an "up-regulated pathway"
  would become a "down-regulated" one. This failure mode is silent and would look
  plausible in a report.
- Even with signs fixed, enrichment magnitudes would inherit unvalidated effect sizes.

## What a future implementation would need

1. **Full-length predictions.** Phase 3 produced one (512 entries, 507 distinct genes,
   ending at EOS). Pathway results from a single cell should be labelled as such.
2. A **fixed gene universe** derived from `genes.npy`, with a recorded checksum.
3. **Gene-set sources with checked licences** before anything is committed or
   redistributed: MSigDB hallmark sets are not freely redistributable under all uses, so
   Gene Ontology and Reactome are the safer starting points. Licences must be reviewed
   before any set file enters the repository.
4. **Identifier mapping** to whatever the gene sets use, with unmapped genes counted, not
   dropped silently.
5. **Separation of directions**, with up and down reported apart from each other.
6. **Baselines**: enrichment of a random gene list of the same size from the same
   universe, so a "significant" pathway can be judged.
7. **Honest labelling in the app**: pathway results would be interpretations of an
   unvalidated prediction, not evidence about biology.

## Recommendation

If pathway analysis is approved later, start with over-representation analysis of the
unique signed gene sets against Gene Ontology and Reactome, with explicit identifier
mapping, the `genes.npy` universe, Benjamini–Hochberg correction and directions kept
separate. Do not build anything on decoded values. Treat ranked
enrichment as a second step, requiring an explicit, documented ranking statistic.
