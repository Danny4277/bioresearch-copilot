# Phase 3 experiment artifacts

New experimental outputs, kept separate from the v0.1.3 reference prediction in
[`../gpu_reference/`](../gpu_reference/), which **no Phase 3 code writes to**.

Findings: [`docs/phase3/findings.md`](../../docs/phase3/findings.md).

| Path | What it is |
|---|---|
| `baseline50_mps/` | 50-token greedy re-run of the reference context on Apple MPS |
| `long8192_mps/` | Long greedy run, 8192-token budget — stopped at EOS after 1,026 tokens (512 genes) |
| `long_repeat_mps/` | The same long run again, same machine, to test determinism |
| `divergence_baseline50_mps.json` | Step-by-step logit margins explaining why the re-run differs from the reference |
| `decoder_factorial.json` | 960 synthetic decoder probes: length × composition × rank × baseline |

Each run directory holds one manifest and its inputs and outputs:

| File | Contents |
|---|---|
| `run.json` | Full manifest: model and revision, context, prompt checksum and the checks against the committed reference, generation settings, termination reason, parsed gene counts and every parsing problem, environment, dtype, quantization and offload state, timing, memory, file checksums |
| `prompt.txt` | The exact prompt used |
| `token_ids.json` | Raw generated token ids |
| `generated_text.txt` | Decoded text |
| `decoder_analysis.json` | Prefix decoding, sign agreement by depth and rank, residual distributions (long runs only) |
| `partial_token_ids.json` | Only present if a run was interrupted: the last checkpoint |

## Reproducing

```bash
python scripts/phase3_generate.py --name <name> --max-new-tokens 8192
python scripts/phase3_decoder_analysis.py prefixes --run <name>
python scripts/phase3_decoder_analysis.py factorial
python scripts/phase3_divergence.py --run baseline50_mps --repeat-check
```

On a free Colab T4, run [`notebooks/03_phase3_generation.ipynb`](../../notebooks/03_phase3_generation.ipynb)
instead; it clones this branch and calls the same scripts.

Everything is pinned to `google/cellgemma-e4b` revision
`6212145e0131d3744171739ea5232afc6aaa7c76`, uses greedy decoding, and rebuilds the prompt
from the model repository, refusing to run if the rebuilt inputs differ from the committed
reference arrays. Model weights, credentials and dataset files are not committed.
