# Phase 3 findings: longer generation, reproduction and decoder behaviour

Status: **experimental results, 2026-12-15, reconciled after independent review.** No
production behaviour changed: the public application still interprets the original
precomputed reference prediction, with prompt v2, retrieval, ranking and validation as
released in v0.1.3.

All runs use the pinned revision `6212145e0131d3744171739ea5232afc6aaa7c76`, greedy
decoding, and the reference context: MYC CRISPRi knockdown, K562 control cell 0
(`GGGACCTGTCATGGCC-1`), k562 ExpressionDecoder. The prompt was rebuilt from the model
repository and verified against the committed reference arrays (gene order, control
expression, mean-shift baseline, cell ID all identical) before any generation.

## Headline results

1. **One naturally terminated prediction.** For this model, cell, perturbation and
   generation configuration, greedy generation with an 8,192-token budget stopped on its
   own at `<eos>` after 1,026 tokens. The output holds **512 valid signed gene entries**
   (256 `+`, 256 `−`) naming **507 distinct genes**: five genes appear twice, and one
   dangling `+` precedes EOS. The budget was never reached. This does not mean every
   CellGemma prediction has 512 entries, and natural termination is not evidence that the
   list is biologically complete.
2. **The real-prefix experiment supports truncation as the explanation for the original
   top-of-list sign disagreement.** Decoded inside the full prediction, the first 25
   generated entries agree with their tokens **25 of 25**, and so do all 25 genes of the
   committed T4 reference. The same first 25 entries gave **0 of 25** when decoded as a
   25-entry list.
3. **Sign agreement is not validation, and it decays with depth.** Across all 512 entries,
   **273** residual signs agree with their tokens; in the bottom quarter of each direction
   list, none do. No decoded value has been compared with a measurement, and decoded
   values stay excluded from report generation.
4. **Same-configuration runs repeat exactly; cross-configuration runs do not.** On the
   M4 Pro, the 50-token run equals the first 25 entries of the long run, and a repeat of
   the long run gave byte-identical token IDs. The original T4 reference shares 22 of its
   25 genes with the MPS output but differs in membership and order in both direction
   lists. Teacher-forcing shows the generation is sensitive to numerical precision at
   near-tied steps; it does not establish what caused the T4-versus-MPS difference.

## Corrections made after review

The first version of this document (commit `84edf43`) reported some numbers that the
reconciled analysis changes or relabels. Every corrected value below is recomputed from
the saved token IDs and the cached, checksum-verified decoder; no prediction was
regenerated.

| Statement | Before | After | Why |
|---|---|---|---|
| `+GYPB` residual drift | −0.112 (25) → −0.058 (128) → +0.136 (512) | first occurrence: −0.1115 → **+0.0311** → **+0.3737**; the repeat at position 67: −0.0578 (128) → +0.1360 (512) | The drift table was keyed by signed gene, so the repeat overwrote the first occurrence. It is now keyed by occurrence. |
| Prediction size | "512 genes" | 512 valid signed entries, 507 distinct genes, 5 repeats, 1 dangling sign | Entries and distinct genes were not distinguished. |
| Agreement over distinct genes | not reported | 269 of 507 (first occurrence); 268 of 507 (the notebook's per-gene vector) | New, under explicit duplicate policies. |
| Baseline comparison | "exact token-prefix agreement 5 of 25"; "the `+` list is in the same order" | common prefix **5 entries**; positional signed agreement **12 of 25**; `+` lists differ in membership (`HEMGN`, `NENF` vs `TXNIP`, `CCND3`); `−` lists differ by one gene (`RRP1B` vs `TCP1`) | The prefix length was labelled as positional agreement, and the `+` list claim was wrong. |
| Cause of the T4/MPS difference | "numerical, not biological"; "bf16's representable spacing" decides it | sensitivity to numerical precision is supported; the cause is not established | Software, hardware, kernels, precision, cache behaviour and the unrecorded original configuration all differ. |
| Memory | "Peak during the long run: 16.19 GiB" | 16.19 GiB driver allocation **after** generation; no peak was recorded | The manifest records memory after load and after generation only. |
| Replogle controls | "97 non-targeting controls" | 109 non-targeting pseudobulk rows, 97 flagged `core_control`; rows, not cells | Rows were described as controls without saying what a row is. |

Unchanged after reconciliation: 25/25 for the first 25 entries; 25/25 for the reference
genes; 50/50, 123/128, 242/256 and 273/512 cumulative agreement; 481/512 decoder-free
control direction; the per-quarter table; residual distributions; the factorial marginals.

## 1. Hardware feasibility

Colab was not used, because access needs the user. The local machine was sufficient, so
the experiments below are real runs. A Colab notebook is still provided.

| | Measured |
|---|---|
| Machine | Apple M4 Pro, 24 GiB unified memory, macOS |
| Backend | PyTorch 2.15.0 MPS, transformers 5.26.0 |
| Weights | bf16, no quantization, no CPU or disk offloading |
| Memory after load | 14.53 GiB allocated by tensors, 15.13 GiB driver allocation |
| Memory after generation | 14.53 GiB tensors; driver allocation 16.19 GiB (long run, and its repeat) and 17.98 GiB (50-token run) |
| Peak memory | **not recorded**: MPS exposes current, not peak, allocation, and the scripts sampled it only after load and after generation |
| Load time | ~16 s (weights cached locally; 15.5 GB downloaded once, free and ungated) |
| Throughput | 4.73 tokens/s for the long run, 4.27 for its repeat; 1.03 tokens/s for the 50-token run, which is dominated by warm-up |
| Long run wall time | 216.7 s for 1,026 tokens (repeat: 240.5 s) |
| Prompt | 4,484 tokens; prompt + 8,192 = 12,676, inside the model card's 16K context |

Notes:

- **No paid compute, no billing, no quantization.** Total cost $0.
- A free Colab T4 has 16 GiB, about the size of the bf16 weights alone, so the notebook
  warns that offloading is likely there and records it in the manifest.
- **CPU float32 was not attempted**: 8B parameters in float32 is about 32 GiB, more than
  this machine's memory.

## 2. Baseline reproduction (50 tokens, greedy)

`benchmarks/phase3/baseline50_mps/`, `benchmarks/phase3/reproduction_comparison.json`

| | Reference (T4, 2026-12-05) | Re-run (M4 Pro MPS) |
|---|---|---|
| Signed entries | 25 (13 `+`, 12 `−`) | 25 (13 `+`, 12 `−`) |
| Termination | not recorded | **token budget** (50 of 50, no EOS) |
| Alternating signs | yes | yes |

Six measures, kept apart because none implies another:

| Measure | Result |
|---|---|
| Exact common prefix | **5 entries** |
| Positional signed agreement | **12 of 25** |
| Gene-set overlap | **22 of 25** (signed overlap also 22) |
| `+` list | same length (13); membership differs: reference only `HEMGN`, `NENF`; MPS only `TXNIP`, `CCND3` |
| `−` list | same length (12); membership differs: reference only `RRP1B`; MPS only `TCP1` |
| Rank correlation among the 22 shared genes | Spearman **0.992** |
| Same-configuration repeatability | 50-token run = first 25 entries of the long run, token IDs identical; long run repeated with identical token IDs |
| Cross-configuration reproducibility | **not achieved**: T4 reference and MPS output differ |

This is **not** an exact reproduction, and it is not treated as one.

### What the teacher-forcing analysis shows, and what it does not

`benchmarks/phase3/divergence_baseline50_mps.json`

- Teacher-forcing the committed reference sequence through the MPS model: **49 of 50**
  steps pick the reference token.
- The single mismatch is at step 13, choosing `SLC25A37` (logit 27.125) over `ALAS2`
  (27.0), a margin of **0.125**.
- Across all 50 steps the median top-1 minus top-2 margin is **21.7**, but **18 of 50**
  steps have a margin below 1.0, and the smallest margins are all exactly 0.125, which is
  the spacing between representable bfloat16 values near 27.
- Free-running cached decoding on the same machine produced a different sequence from its
  own teacher-forced choices, so incremental and full-sequence computation already differ
  numerically here.

**Supported:** the greedy choice at several steps is decided by margins at the limit of
the precision the model computes in, so small numerical differences can change the
output order.

**Not established:** that bf16 precision alone caused the T4-versus-MPS difference. The
two runs also differ in hardware, software versions, attention and matrix kernels, cache
behaviour, and the original run's generation configuration, which was not fully
recorded. A CUDA comparison would narrow this down; it was not run.

## 3. Long generation

`benchmarks/phase3/long8192_mps/`

| | Measured |
|---|---|
| Budget | 8,192 new tokens |
| Generated | **1,026 tokens** |
| Termination | **`eos`** (token id 1), budget not reached |
| Valid signed gene entries | **512** (256 `+`, 256 `−`) |
| Distinct genes | **507** |
| Repeated entries | **5**: `+GYPB` (positions 1, 67), `-WDR43` (4, 306), `-NOP16` (32, 212), `-NOLC1` (50, 70), `-POLR3G` (132, 288); each repeat has the same sign as the first occurrence |
| Signs strictly alternating | yes, across all 512 entries |
| Out-of-vocabulary genes | 0 |
| Malformed tokens | 0 |
| Contradictory signs | 0 |
| Dangling sign before EOS | 1: the text ends `... -MARS2 +` and then EOS |

Repeats and the dangling sign are recorded, not cleaned. The official notebook's parser
keeps repeats as separate decoder inputs and drops the dangling sign without comment.

The 50-token reference covers the first 4.9% of this prediction's entries. The result is
specific to this cell and configuration; other cells or perturbations may terminate
earlier or later.

### The first 25 entries, long run versus reference

The first 25 entries of the long run are identical to the 50-token MPS run, so the
comparison with the T4 reference is the one in section 2: common prefix 5, positional
agreement 12 of 25, gene overlap 22 of 25, Spearman 0.992.

## 4. Decoder behaviour on real prefixes

`benchmarks/phase3/long8192_mps/decoder_analysis.json` and
`benchmarks/phase3/long8192_mps/decoder_occurrences.csv` (one row per occurrence per
prefix, 1,177 rows). The official pinned k562 decoder, direction flags unchanged,
applied to prefixes of the single long sequence.

### Duplicate policies

| Policy | Definition | Used for |
|---|---|---|
| **Occurrence** | Every generated entry, repeats included | The notebook's decoder input: each repeat gets its own row, its own within-direction rank, and counts towards both list lengths |
| **First occurrence** | Each gene once, at its first entry | Tracking a gene across prefixes; unique-gene summaries |
| **Notebook vector** | Each gene once, with the value the notebook's per-gene vector ends up holding | What `residual_vec[indices] = deltas` produces; with numpy 2.5.5 the last-written repeat wins, which numpy does not guarantee |

### Agreement by prefix

| Prefix | Entries (distinct) | Token vs residual: occurrence | first occurrence | notebook vector | Token vs change against control (occurrence) |
|---|---|---|---|---|---|
| 50 tokens | 25 (25) | **0 / 25** | 0 / 25 | 0 / 25 | 11 / 25 |
| 256 tokens | 128 (126) | 36 / 128 | 36 / 126 | 35 / 126 | 92 / 128 |
| 1,024 tokens | 512 (507) | 273 / 512 | 269 / 507 | 268 / 507 | 402 / 512 |
| Full (1,026) | 512 (507) | **273 / 512** | **269 / 507** | **268 / 507** | 402 / 512 |

### Cumulative agreement by generation depth, inside the full decode

| First N entries | Occurrence | First occurrence only |
|---|---|---|
| 25 | **25 / 25** | 25 / 25 |
| 50 | **50 / 50** | 50 / 50 |
| 128 | 123 / 128 | 121 / 126 |
| 256 | 242 / 256 | 239 / 253 |
| 512 | 273 / 512 | 269 / 507 |

The 25 reference genes, each decoded at its first occurrence in the full list: **25 of
25** agree.

### By quarter of each direction list (full decode, occurrence level)

| Quarter | `+` list | `−` list |
|---|---|---|
| 1st (top) | 59 / 64 | 64 / 64 |
| 2nd | 56 / 64 | 63 / 64 |
| 3rd | 12 / 64 | 19 / 64 |
| 4th (bottom) | **0 / 64** | **0 / 64** |

### Repeated genes

| Entry | Position | Rank in direction | Residual | Agrees |
|---|---|---|---|---|
| `+GYPB` #1 / #2 | 1 / 67 | 0 / 33 | +0.3737 / +0.1360 | yes / yes |
| `-WDR43` #1 / #2 | 4 / 306 | 1 / 152 | −0.5876 / +0.0053 | yes / **no** |
| `-NOP16` #1 / #2 | 32 / 212 | 15 / 105 | −0.4324 / −0.0348 | yes / yes |
| `-NOLC1` #1 / #2 | 50 / 70 | 24 / 34 | −0.3707 / −0.2886 | yes / yes |
| `-POLR3G` #1 / #2 | 132 / 288 | 65 / 143 | −0.1646 / −0.0051 | yes / yes |

The same gene, with the same token and baseline, decodes to different values at its two
positions, because within-direction rank is a decoder feature. Collapsing repeats by
symbol therefore changes results; that is the defect the review found.

### Other measurements on the full decode

- Residuals: median −0.0003, mean absolute 0.104, range −0.611 to 0.456; **6 exactly
  zero**, none non-finite.
- Change against the untreated control: 35 exactly zero, none non-finite.
- Predicted expression below zero: **1 entry**, `+ENTPD8` (position 279), at
  −1.5 × 10⁻¹¹ against a baseline of 2.4 × 10⁻⁴. That is floating-point noise at the
  decoder's soft clamp, not a substantive violation of its non-negativity.
- **Residuals move as the list grows**, because both list-length features feed the
  decoder. First occurrences: `+GYPB` −0.1115 at 25 entries, +0.0311 at 128, +0.3737 at
  512; `-VIM` +0.0616, −0.2328, −0.6105. The sign and the magnitude of one entry depend on
  how many other entries were generated.

### Decoder-free direction check, at full length

For a token, the direction against the untreated control can be read without the decoder
from the dataset mean shift (baseline minus control). The v0.1.3 limitations report this
for 23 of the reference's 25 tokens. Over the full prediction it holds for **481 of 512**
entries (476 of 507 distinct genes). For most entries the decoder is not needed to place
the prediction on one side of the control; it is needed only for magnitudes, which are
unvalidated.

### What this supports, and what it does not

**Supported:** the v0.1.3 observation that all 25 residuals disagree with their tokens is
explained by decoding a truncated list. Decoded inside a real, naturally terminated
prediction, the same 25 entries agree 25 of 25.

**Not supported:** any claim that the decoder is validated or usable. Its signs agree with
the tokens for roughly the top half of each direction list and collapse below that, for
reasons not yet known. Sign agreement says nothing about whether magnitudes are right,
and nothing has been compared with measured expression. Decoded values remain excluded
from production report generation.

## 5. Synthetic factorial probe

`benchmarks/phase3/decoder_factorial.json`: 960 synthetic feature vectors, varying total
length, `+`/`−` composition, within-direction rank and baseline expression independently.
These are decoder inputs, not predictions, and the results describe only the tested grid.

Share of cells whose residual sign matches the direction flag:

| Factor | Result |
|---|---|
| Total length (top rank, pooled over composition and baseline) | 25: 0.43 · 50: 0.47 · 100: 0.53 · 200: 0.93 · 400–3,200: **1.00** |
| `+` share at total 200 | 0.1: 1.00 · 0.3: 1.00 · 0.5: 1.00 · 0.62: 1.00 · 0.9: 0.67 |
| `+` share at total 25 | 0.1: 0.50 · 0.3: 0.50 · 0.5: 0.50 · 0.62: 0.33 · 0.9: 0.33 |
| Rank fraction at total 800 | 0.0: 1.00 · 0.1: 1.00 · 0.5: 0.67 · 0.9: **0.00** |
| Baseline quantile at total 200 | q10: 0.90 · q50: 0.90 · q90: 1.00 |
| Direction at total 200 | up: 0.87 · down: 1.00 |

**Within these configurations,** total length and within-direction rank have strong
effects: every tested composition fails at total 25, and rank fraction 0.9 gives 0% at
total 800. Composition showed an effect only at the most lopsided share tested (90% `+`),
and baseline quantile a small one. These are the tested levels only: composition and
baseline may matter elsewhere, and the grid is coarse.

The real 512-entry decode shows the same depth pattern as the rank factor, so that effect
is not only a property of synthetic inputs.

## 6. Reproducibility

- Artifacts: `benchmarks/phase3/` holds one directory per run with `run.json` (full
  manifest), `prompt.txt`, `token_ids.json` and `generated_text.txt`; the long run adds
  `decoder_analysis.json` and `decoder_occurrences.csv`. At the top level:
  `decoder_factorial.json`, `divergence_baseline50_mps.json`,
  `reproduction_comparison.json`. Every run manifest carries sha256 checksums of its own
  files.
- Nothing in `benchmarks/gpu_reference/` was written to; the v0.1.3 reference files are
  byte-identical.
- To reproduce locally:
  `python scripts/phase3_generate.py --name <name> --max-new-tokens 8192`, then
  `python scripts/phase3_decoder_analysis.py prefixes --run <name>` and
  `python scripts/phase3_decoder_analysis.py compare`.
- To reproduce on a free Colab T4: `notebooks/03_phase3_generation.ipynb`.
- No credentials, model weights or dataset files are committed. The 76 MB Replogle
  pseudobulk file used for the feasibility check was downloaded to a scratch directory and
  left out of the repository.

## 7. Open questions

1. Why does sign agreement collapse in the bottom half of each direction list?
2. Are decoded magnitudes right anywhere? Nothing has been compared with measurements.
3. Was MYC held out when the released checkpoint was trained? Unknown, and it decides
   whether any comparison with Replogle data is more than a training-family consistency
   check.
4. Does the `tahoe` (drug) decoder behave the same way?
5. What caused the T4-versus-MPS difference? A CUDA run with a recorded configuration
   would separate hardware and kernels from precision.
6. Why does the model repeat five genes and emit a trailing sign before EOS?
7. Do other cells and perturbations terminate at similar lengths?
