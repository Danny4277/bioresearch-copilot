# Phase 3 experiment artifacts

New experimental outputs, kept separate from the v0.1.3 reference prediction in
[`../gpu_reference/`](../gpu_reference/), which **no Phase 3 code writes to**.

Findings: [`docs/phase3/findings.md`](../../docs/phase3/findings.md).

| Path | What it is |
|---|---|
| `baseline50_mps/` | 50-token greedy re-run of the reference context on Apple MPS |
| `long8192_mps/` | Long greedy run, 8192-token budget: stopped at EOS after 1,026 tokens (512 signed entries, 507 distinct genes) |
| `long_repeat_mps/` | The same long run again, same machine: identical token IDs |
| `divergence_baseline50_mps.json` | Teacher-forced logit margins for the reference sequence: shows near-tied steps, does not by itself establish why the re-run differs |
| `reproduction_comparison.json` | Common prefix, positional agreement, gene overlap, per-direction membership and rank correlation, same- and cross-configuration |
| `decoder_factorial.json` | 960 synthetic decoder probes: length × composition × rank × baseline |

Each run directory holds one manifest and its inputs and outputs:

| File | Contents |
|---|---|
| `run.json` | Full manifest: model and revision, context, prompt checksum and the checks against the committed reference, generation settings, termination reason, parsed gene counts and every parsing problem, environment, dtype, quantization and offload state, timing, memory, file checksums |
| `prompt.txt` | The exact prompt used |
| `token_ids.json` | Raw generated token ids |
| `generated_text.txt` | Decoded text |
| `decoder_analysis.json` | Prefix decoding under three documented duplicate policies, cumulative agreement by depth, agreement by rank, residual distributions, occurrence-keyed tracking (long run only) |
| `decoder_occurrences.csv` | One row per generated entry per prefix, repeats kept: position, direction, rank, occurrence index, baseline, control, residual, predicted change, agreement flags (long run only) |
| `partial_token_ids.json` | Only present if a run was interrupted: the last checkpoint |

## Reproducing

```bash
python scripts/phase3_generate.py --name <name> --max-new-tokens 8192
python scripts/phase3_decoder_analysis.py prefixes --run <name>
python scripts/phase3_decoder_analysis.py factorial
python scripts/phase3_decoder_analysis.py compare
python scripts/phase3_divergence.py --run baseline50_mps --repeat-check
```

On a free Colab T4, run [`notebooks/03_phase3_generation.ipynb`](../../notebooks/03_phase3_generation.ipynb)
instead; it clones the `v0.1.4` release tag and calls the same scripts.

Everything is pinned to `google/cellgemma-e4b` revision
`6212145e0131d3744171739ea5232afc6aaa7c76`, uses greedy decoding, and rebuilds the prompt
from the model repository, refusing to run if the rebuilt inputs differ from the committed
reference arrays. Model weights, credentials and dataset files are not committed.

## Redistribution

- Generated token IDs, text and decoded values are outputs of `google/cellgemma-e4b`,
  released under Apache-2.0, which places no restriction on model outputs.
- `prompt.txt` contains gene symbols and expression values for one control cell, taken
  from the model repository's own sample files (Apache-2.0) and already committed in
  `../gpu_reference/`. It holds no donor or patient information.
- No Replogle (CC BY 4.0) data or values derived from it are committed; the feasibility
  counts in `docs/phase3/` are summary facts, attributed to the source.
