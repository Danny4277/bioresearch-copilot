# Decoder direction caveat

Status: **explanation revised 2026-12-14 (v0.1.3); still unconfirmed.** Nothing here changes
the committed GPU reference outputs. Decoded values stay experimental and out of every
report and prompt.

See also the consolidated [scientific limitations](limitations.md).

## What CellGemma predicts

CellGemma's primary output is a ranked list of signed gene tokens (`+GYPB -VIM ...`). A
token's sign is the predicted **residual**: the perturbation-specific shift relative to
the dataset-wide **mean-shift baseline** (the control cell plus the average response
across perturbations). It is not necessarily a change relative to the untreated control.

The official notebook then turns the tokens into numbers with a small MLP, the
`ExpressionDecoder`. Its input for each gene is the notebook's `is_up` flag (1 for `+`,
0 for `−`), the gene's rank within its direction, the lengths of the `+` and `−` lists, a
task indicator, and the gene's baseline value. Then:

- `residual` = decoder output
- `predicted_expr` = baseline + residual
- `LFC` = predicted_expr − control

## What we observed (unchanged)

Rebuilding the notebook's k562 decoder on CPU from the published weights at the pinned
revision reproduces both committed runs' `predicted_expr` within numerical tolerance
(`np.allclose`, absolute tolerance 1e-4). On the 25-gene MYC/K562 predictions:

| Comparison | Greedy run | Sampled run |
|---|---|---|
| Token sign vs decoded residual sign (notebook encoding) | 0 of 25 | 0 of 25 |
| Same, `is_up` flipped (diagnostic only) | 22 of 25 | 21 of 25 |
| Token sign vs decoded LFC sign | 11 of 25 | 13 of 25 |

The LFC also carries the mean shift, so its sign can legitimately differ from a token.

## What the 2026-12-14 investigation found

`scripts/investigate_decoder.py` reproduces everything below offline, at the pinned
revision and decoder checksums. It writes
[`benchmarks/decoder_investigation/k562_myc_cell0.json`](../benchmarks/decoder_investigation/k562_myc_cell0.json).
`--check` recomputes and compares.

**Confirmed (measured):**

1. **The stored training-feature statistics describe long lists.** The decoder's first
   BatchNorm layer stores running means and variances of its training inputs. The stored
   mean of the `+` list-length feature is 1,022 genes (SD 594), of the `−` list-length
   feature 625 (SD 434), and of the within-direction rank 489. These predictions have 13
   and 12 genes, 1.4–1.7 SD below those means. A mean and a standard deviation do not give
   the full training range, or how often lists this short occurred in training; they show
   only that these lists are far shorter than the average.
2. **The flag pairing matches the notebook.** In training, `is_up` was 1 for 62.05% of
   rows. That equals the share of the first length feature,
   1,022 / (1,022 + 625) = 62.06%. The flag and the two length features are paired as the
   notebook builds them.
3. **Changing both list-length features restores agreement in the tested
   configurations.** The counterfactual keeps each run's own 25 genes, within-direction
   ranks and baselines, and changes only the two direction-specific list-length features
   (`n_up` and `n_down`), together:

   | Total list length | 25 | 50 | 100 | 200 | 400 | 800 | 1,600 | 3,200 |
   |---|---|---|---|---|---|---|---|---|
   | Greedy: sign agreement | 0/25 | 1/25 | 9/25 | 25/25 | 25/25 | 25/25 | 25/25 | 25/25 |
   | Sampled: sign agreement | 0/25 | 0/25 | 8/25 | 25/25 | 25/25 | 25/25 | 25/25 | 25/25 |

   62% of each total is placed in the `+` list (the share implied by the stored means).
   Both features change together at this fixed allocation, so the counterfactual does not
   separate the effect of total length from that of the `+`/`−` composition. The inputs
   are synthetic, not predictions.

   This counterfactual is relevant because greedy decoding is deterministic. A longer
   greedy generation for the same prompt is expected to begin with the same 25 tokens, so
   that only the list lengths would change for them. That is an expectation to test, not a
   guarantee: different hardware, software versions or numerical precision can change
   greedy output.
4. **Agreement deteriorates toward the bottom of a long list.** On synthetic long lists
   (200–3,200 genes), the decoded residual has the flag's sign for every tested gene in
   the top quarter of each list. At the midpoint the results are mixed. In the bottom
   quarter the sign is reversed. See `whole_list_profile` in the results.
5. **The flip's agreements are an artefact.** Under the flipped flag, the residuals that
   still disagree all belong to `+` genes with low baselines (≤ 0.52). Flipping does not
   repair the decoder's behaviour on short lists.

**Most likely explanation (hypothesis):**

- The 0/25 disagreement is most likely a consequence of decoding a truncated 25-gene list,
  far shorter than the average list lengths in the decoder's stored training-feature
  statistics. Those statistics cannot show how often lists this short occurred in
  training.
- It is most likely not an error in how the notebook encodes `is_up`. The earlier
  suggestion of a "possible direction-encoding issue" is withdrawn as the leading
  explanation.

**Not established:**

- That the decoder issue is resolved. It is not.
- A full-length prediction has not been decoded. The counterfactual uses synthetic list
  lengths, and the actual lengths for this cell are unknown.
- Whether total length or the `+`/`−` composition drives the change; they were varied
  together.
- Why signs reverse in the lower part of long synthetic lists, and whether decoded magnitudes are
  accurate anywhere. Sign agreement would not make decoded numbers trustworthy: that needs
  comparison with measured expression.
- Whether the `tahoe` (drug) decoder behaves the same way.
- How the 50-token walkthrough setting interacts with the decoder upstream. This is not
  reported as an upstream bug.

## A decoder-free direction check

The tokens alone settle the direction versus the untreated control for most genes:

- `baseline = max(0, control + mean_shift)` and `predicted = baseline + residual`.
- So when a token's sign and the gene's mean shift have the same sign, the prediction is
  on that side of the control.
- This holds for **23 of 25** greedy tokens. For `−VIM` and `+UROD` the direction versus
  the control depends on magnitudes that the tokens do not carry.
- For the sampled run, it holds for 22 of 25; the exceptions are `−VIM`, `+HBG2` and
  `+HBG1`.

This is arithmetic on the prediction. It is not evidence that the prediction is
biologically right.

## How the project handles it

- **Primary prediction:** the ranked signed tokens, labelled as residuals relative to the
  mean-shift baseline (app, reports, prompt v2).
- **Decoded values:** shown only in a secondary, experimental section of the app, with the
  revised caveat. They are excluded from Gemini's prompt (since `research-report-v2`) and
  from report conclusions.
- **Historical reports:** the Step 3 (`research-report-v1`) report and the Step 4 report
  are preserved as recorded, with dated annotations.

## Possible next steps (each needs approval)

1. Generate a full-length prediction for the same cell with a large token budget. Record
   whether generation ended on the end-of-turn token or on the budget, then decode it.
   Agreement between tokens and residuals would support the explanation above. Continued
   disagreement would reopen the encoding question. This needs a GPU.
2. Ask the CellGemma maintainers whether the decoder is meant for truncated lists.
3. Compare decoded values with measured K562 CRISPRi expression for MYC, if a suitable
   public dataset and licence allow.

## History

- **2026-12-05.** First recorded as a "suspected, unconfirmed direction-encoding issue",
  from the 0/25 and 22/25 results.
- **2026-12-14.** Explanation revised as above. The earlier wording remains in the
  v0.1.0–v0.1.2 release notes and CHANGELOG entries, which are historical records.
