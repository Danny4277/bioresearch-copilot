# Phase 3 findings: longer generation, reproduction and decoder behaviour

Status: **experimental results, 2026-12-15, for review.** Branch
`phase3-cellgemma-generation`, not merged. Nothing in the released v0.1.3 application,
prompt, retrieval pipeline or reference artifacts was changed.

All runs use the pinned revision `6212145e0131d3744171739ea5232afc6aaa7c76`, greedy
decoding, and the reference context: MYC CRISPRi knockdown, K562 control cell 0
(`GGGACCTGTCATGGCC-1`), k562 ExpressionDecoder. The prompt was rebuilt from the model
repository and verified against the committed reference arrays (gene order, control
expression, mean-shift baseline, cell ID all identical) before any generation.

## Headline results

1. **A full prediction for this cell is 512 genes, not 8192 tokens.** Greedy generation
   with a budget of 8192 **stopped on its own at 1,026 tokens** with the `<eos>` token:
   256 `+` genes and 256 `-` genes. The budget was never reached.
2. **The Phase 2 explanation is confirmed for the top of the list.** Decoded inside the
   full 512-gene prediction, the first 25 generated genes agree with their tokens
   **25 of 25** — the same genes that gave **0 of 25** when decoded as a truncated
   25-gene list. Truncation caused the sign disagreement reported in v0.1.3.
3. **It is not a clean bill of health for the decoder.** Over the whole 512-gene list,
   only **273 of 512** residual signs agree, because agreement decays with depth and
   reverses completely in the bottom quarter. The decoder is usable for the top of a
   full-length list and not for its tail.
4. **The reference run was not exactly reproduced, for a numerical reason.** A re-run on
   Apple MPS gives 22 of 25 of the same genes but a different `−`-list order. Teacher-forcing
   the reference sequence through this machine reproduces **49 of 50** steps, and the one
   mismatch has a logit margin of **0.125** against a typical margin of 21.7. That margin
   is bf16's representable spacing at those logits: the ordering of near-tied genes is
   not numerically determined.

## 1. Hardware feasibility

Colab was not used: access needs the user. The local machine turned out to be sufficient,
so the experiments below are real, not a handoff. A Colab notebook is still provided.

| | Measured |
|---|---|
| Machine | Apple M4 Pro, 24 GiB unified memory, macOS |
| Backend | PyTorch 2.15.0 MPS, transformers 5.26.0 |
| Weights | bf16, no quantization, no CPU or disk offloading |
| Memory after load | 14.53 GiB allocated, 15.13 GiB driver-allocated |
| Peak during the long run | 16.19 GiB driver-allocated |
| Load time | ~16 s (weights cached locally; 15.5 GB downloaded once, free and ungated) |
| Throughput | 4.73 tokens/s over the long run; 1.03 tokens/s for the 50-token run, which is dominated by warm-up |
| Long run wall time | 216.7 s for 1,026 tokens |
| Prompt | 4,484 tokens; prompt + 8,192 = 12,676, inside the model card's 16K context |

Notes:

- **No paid compute, no billing, no quantization.** Total cost $0.
- A free Colab T4 has 16 GiB, below the ~16 GiB of bf16 weights plus activations, so the
  notebook warns that offloading is likely there and records it in the manifest.
- **CPU float32 was not attempted**: 8B parameters in float32 is about 32 GiB, more than
  this machine's memory.

## 2. Baseline reproduction (50 tokens, greedy)

`benchmarks/phase3/baseline50_mps/`

| | Reference (T4, 2026-12-05) | Re-run (M4 Pro MPS) |
|---|---|---|
| Signed genes | 25 (13 `+`, 12 `−`) | 25 (13 `+`, 12 `−`) |
| Termination | not recorded | **token budget** (50 of 50, no EOS) |
| Alternating signs | yes | yes |

Comparison:

- Identical text: **no**.
- Exact token-prefix agreement: **5 of 25** signed genes.
- Gene overlap: **22 of 25**; signed-gene agreement 22 of 25.
- The `+` list is in the same order; the `−` list is permuted
  (`-TSR1/-PSMG1/-NDUFAF2` where the reference has `-RRP1B/-TSR1/-PSMG1`).

This is **not** an exact reproduction, and it is not treated as one.

### Why it differs

`benchmarks/phase3/divergence_baseline50_mps.json`

- **Same machine, same configuration, regenerated: identical.** The local run is
  deterministic.
- Teacher-forcing the committed reference sequence through this machine: **49 of 50**
  steps pick the reference token.
- The single mismatch is at step 13, choosing `SLC25A37` (logit 27.125) over `ALAS2`
  (27.0) — a margin of **0.125**.
- Across all 50 steps the median top-1 minus top-2 margin is **21.7**, but **18 of 50**
  steps have a margin below 1.0, and the smallest margins are all exactly 0.125.
- 0.125 is the spacing between representable bfloat16 values near 27. At these steps the
  two candidate genes are tied to the precision the model computes in.

**Conclusion:** the difference is numerical, not biological. Which of two near-tied genes
comes first is decided by hardware and kernel details, not by the model's biology. A
corollary worth recording: the same machine produced a different free-running sequence
from its own teacher-forced choices, because cached incremental decoding and a single
full-sequence forward pass differ numerically at this precision.

## 3. Long generation

`benchmarks/phase3/long8192_mps/`

| | Measured |
|---|---|
| Budget | 8,192 new tokens |
| Generated | **1,026 tokens** |
| Termination | **`eos`** (token id 1), budget not reached |
| Valid signed genes | **512** (256 `+`, 256 `−`) |
| Signs strictly alternating | yes, across all 512 |
| Out-of-vocabulary genes | 0 |
| Malformed tokens | 0 |
| Duplicate genes | **5** (`+GYPB`, `-NOLC1`, `-NOP16`, `-POLR3G`, `-WDR43` each appear twice) |
| Contradictory signs | 0 |
| Dangling sign at the end | 1 — the text ends `... -MARS2 +` and then EOS |

So the model emitted a final `+` and stopped, and five genes are repeated. Both are
recorded rather than silently cleaned; the notebook's own parser would keep the
duplicates and drop the dangling sign without comment.

**The 50-token reference was 4.9% of this cell's full prediction.**

**Determinism at full length:** the long run was repeated on the same machine
(`long_repeat_mps/`) and produced **byte-identical token ids** — 1,026 tokens, EOS, the
same 512 genes. So this configuration is reproducible; only the comparison *across*
configurations diverges.

### The first 25 genes, long run versus reference

- Exact signed matches in the first 25: 12 of 25.
- Gene overlap: 22 of 25.
- Spearman rank correlation on the 22 shared genes: **0.992**.

The two runs rank the same genes almost identically; they differ in local swaps of
near-tied neighbours, consistent with the margin analysis above.

## 4. Decoder behaviour on real prefixes

`benchmarks/phase3/long8192_mps/decoder_analysis.json`. The official pinned k562 decoder,
direction flags unchanged, applied to prefixes of the single long sequence.

| Prefix | Genes | Token vs residual sign | Token vs change-against-control |
|---|---|---|---|
| 50 tokens | 25 | **0 / 25** | 11 / 25 |
| 256 tokens | 128 | 36 / 128 | 92 / 128 |
| 1,024 tokens | 512 | 273 / 512 | 402 / 512 |
| Full (1,026) | 512 | **273 / 512** | 402 / 512 |

By depth, inside the full 512-gene decode:

| First N generated genes | Agreement |
|---|---|
| 25 | **25 / 25** |
| 50 | **50 / 50** |
| 128 | 123 / 128 |
| 256 | 242 / 256 |
| 512 | 273 / 512 |

By quarter of each direction list (full decode):

| Quarter | `+` list | `−` list |
|---|---|---|
| 1st (top) | 59 / 64 | 64 / 64 |
| 2nd | 56 / 64 | 63 / 64 |
| 3rd | 12 / 64 | 19 / 64 |
| 4th (bottom) | **0 / 64** | **0 / 64** |

Other measurements on the full decode:

- Residuals: median −0.0003, mean absolute 0.104, range −0.611 to 0.456; **6 exactly
  zero**, none non-finite.
- Change against the untreated control: 35 exactly zero, none non-finite.
- Predicted expression below zero: **1 gene**, `+ENTPD8`, at −1.5 × 10⁻¹¹ against a
  baseline of 2.4 × 10⁻⁴. That is floating-point noise at the decoder's soft clamp, not a
  substantive violation of its non-negativity guarantee.
- **Residuals move as the list grows**, because both list-length features feed the
  decoder. `+GYPB`: −0.112 at 25 genes, −0.058 at 128, **+0.136** at 512. `-VIM`: +0.062,
  then −0.233, then −0.611. The same gene with the same token gets a different sign and a
  five-fold different magnitude depending only on how many other genes were generated.

### Decoder-free direction check, at full length

The v0.1.3 limitations note that for 23 of the reference's 25 tokens, the direction
against the untreated control follows from the token and the dataset mean shift alone,
without the decoder. Over the full 512-gene prediction this holds for **481 of 512**
tokens (94%). So for most genes the decoder is not needed to say which side of the
control the prediction falls on; it is needed only for magnitudes, which remain
unvalidated.

### What this settles, and what it does not

**Settled:** the v0.1.3 report that all 25 residuals disagree with their tokens was caused
by decoding a truncated list. Decoded in their proper full-length context, those same 25
genes agree 25 of 25. This was the open question from Phase 2, and it is now answered with
a real full-length prediction rather than synthetic list lengths.

**Not settled, and newly quantified:** the decoder's output is only sign-consistent for
roughly the top half of a full-length list. Below that, agreement collapses to zero. Why
is unknown. Nothing here says the decoded magnitudes are biologically right — no decoded
value has been compared with a measurement.

## 5. Synthetic factorial probe

`benchmarks/phase3/decoder_factorial.json` — 960 synthetic feature vectors, varying total
length, `+`/`−` composition, within-direction rank and baseline expression independently.
These are decoder inputs, not predictions.

Share of cells whose residual sign matches the direction flag:

| Factor | Result |
|---|---|
| Total length (top rank, pooled over composition and baseline) | 25: 0.43 · 50: 0.47 · 100: 0.53 · 200: 0.93 · 400–3,200: **1.00** |
| `+` share at total 200 | 0.1: 1.00 · 0.3: 1.00 · 0.5: 1.00 · 0.62: 1.00 · 0.9: 0.67 |
| `+` share at total 25 | 0.1: 0.50 · 0.3: 0.50 · 0.5: 0.50 · 0.62: 0.33 · 0.9: 0.33 |
| Rank fraction at total 800 | 0.0: 1.00 · 0.1: 1.00 · 0.5: 0.67 · 0.9: **0.00** |
| Baseline quantile at total 200 | q10: 0.90 · q50: 0.90 · q90: 1.00 |
| Direction at total 200 | up: 0.87 · down: 1.00 |

**Length and composition separated:** total length is the dominant factor — every
composition fails at total 25 and every composition except the most lopsided succeeds at
total 200. Composition matters only at the extreme (90% `+`), and baseline expression
barely matters. This answers the question Phase 2 left open, where both length features
were varied together.

**Rank is as important as length**: at a realistic length of 800, position 0.9 down the
list gives 0% agreement. The real 512-gene decode shows the same pattern, so this is not
an artefact of the synthetic probe.

## 6. Reproducibility

- Artifacts: `benchmarks/phase3/` — one directory per run with `run.json` (full manifest),
  `prompt.txt`, `token_ids.json`, `generated_text.txt`, `decoder_analysis.json`, plus
  `decoder_factorial.json` and `divergence_*.json` at the top level. Every run manifest
  carries sha256 checksums of its own files.
- Nothing in `benchmarks/gpu_reference/` was written to; the v0.1.3 reference files are
  byte-identical.
- To reproduce locally:
  `python scripts/phase3_generate.py --name <name> --max-new-tokens 8192`, then
  `python scripts/phase3_decoder_analysis.py prefixes --run <name>`.
- To reproduce on a free Colab T4: `notebooks/03_phase3_generation.ipynb`.
- No credentials, model weights or dataset files are committed. The 76 MB Replogle
  pseudobulk file used for the feasibility check was downloaded to a scratch directory and
  left out of the repository.

## 7. What this implies for the released documentation

v0.1.3 says the short-list explanation is "unconfirmed" and that "no full-length
prediction has been decoded". Both statements are now out of date. **No released
documentation was changed in Phase 3**; a correction would be a separate, approved change,
and should say:

- the explanation is confirmed for the top of a full-length list (25 of 25);
- a full prediction for this cell is 512 genes, ending at EOS, not a truncation at a
  budget;
- decoded signs are nonetheless unreliable below roughly the top half of the list;
- the reference run has not been reproduced exactly, and near-tied gene orderings are
  within bf16 noise.

## 8. Open questions

1. Why does sign agreement collapse in the bottom half of a full-length list?
2. Are decoded magnitudes right anywhere? Nothing has been compared with measurements.
3. Was MYC held out when the released checkpoint was trained? Unknown, and it decides
   whether any comparison with Replogle data is validation or a consistency check.
4. Does the `tahoe` (drug) decoder behave the same way?
5. Does a CUDA run reproduce the original T4 reference exactly, or does it diverge like
   the MPS run? Untested — it needs the Colab notebook.
6. Why does the model emit a trailing sign before EOS, and repeat five genes?
