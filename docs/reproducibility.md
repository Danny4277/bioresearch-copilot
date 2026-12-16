# Reproducibility

Two different things can be reproduced, and they are not the same:

| | Reproducing the historical example | Generating a new live report |
|---|---|---|
| What you get | The exact report recorded on 2026-12-05, byte for byte | A new report, written now |
| Needs | A clone and the `app` extra | Gemini key, embeddings extra, gated model access, a literature index |
| Network | None | Europe PMC and the Gemini API |
| Deterministic | Yes: it is a stored file, nothing is regenerated | No: retrieval is deterministic, Gemini is not |
| Prompt | `research-report-v1`, as recorded and annotated | `research-report-v2` |

If you only want to see what the tool produces, reproduce the example. Generate a live
report when you want to ask your own question.

## What is reproducible, and what is not

**The stored historical example is fixed.** `app/examples/myc_k562_step3_report.json` is
the report generated on 2026-12-05 with prompt `research-report-v1`, committed as a
file. Opening it in example mode re-renders those bytes: the same twelve papers, the
same evidence labels, the same wording, every time, on any machine, with no network.
Its two annotations explain what later changed around it. Nothing about it is
regenerated, and prompt v1 is not used for anything else.

**A live report is a fresh run of prompt `research-report-v2` and cannot be reproduced
word for word.** Four things move underneath it:

1. **Europe PMC changes.** The index grows daily. The same query run a week later
   returns different papers, in a different order, so the evidence set itself differs.
   Retrieval is deterministic only in the sense that the *queries and ranking texts* are
   a pure function of the prediction, the context and your question — not that they
   return the same papers.
2. **Hosted models are revised.** `gemini-3.8-flash` names a model that Google may
   update server-side; the returned `model_version` is recorded in every report, but two
   runs of the "same" model need not behave identically, and generation is not
   deterministic in any case (no temperature is set, so the API default applies).
   Reports therefore differ in wording, in which papers get cited, and sometimes in
   relationship labels.
3. **Your environment differs.** The embedding model version, the sentence-transformers
   and torch versions, the hardware and the floating-point path all affect embeddings
   slightly, which can reorder papers with near-identical scores and change which ones
   make the top `k`.
4. **Your local index differs.** Ranking is over whatever is in `data/index`, which
   depends on which queries you have run before and whether you saved their results.

What *is* guaranteed for a live report is the audit trail, not the text: the prediction
files and their checksums, the queries actually run and how many results each returned,
the requested and returned model, the prompt version and its sha256, the settings, the
latency, the token usage and the validation counts are all recorded in the report and in
both exports. Two different reports can therefore be compared precisely, even though
neither can be re-created exactly.

## Install

**Portable (any platform).** The source of truth for dependencies is `pyproject.toml`:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,app]"                  # offline: app, example, tests
pip install -e ".[dev,embeddings,llm,app]"   # everything, including live reports
```

Python 3.10 or newer; 3.12 is recommended and tested on macOS (Apple silicon), Linux and
Windows. Per-platform steps, including CPU-only PyTorch on Linux, and measured sizes are in
[install.md](install.md).

**Pinned (macOS arm64 only).** `requirements-lock-arm64.txt` is a `pip freeze` of the
Apple-silicon environment in which v0.1.0 was developed, the app screenshotted and the
live demos run. It contains macOS arm64 wheels for torch and tokenizers, so it will not
install elsewhere:

```bash
pip install -r requirements-lock-arm64.txt && pip install -e . --no-deps
```

`requirements.txt` is the unpinned list used by the TPU and Colab notebooks; it is not
the app's dependency list.

## Offline verification from a clean clone

Nothing beyond the dependencies is needed: no API key, no network, no literature index,
no model download.

```bash
git clone https://github.com/Danny4277/perturbevidence && cd perturbevidence
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,app]"
python scripts/verify_offline.py
pytest
```

`scripts/verify_offline.py` checks four things and prints what it found:

1. the committed CellGemma prediction loads, has 25 ranked tokens and still matches its
   recorded checksums and commit;
2. the historical example loads, validates against the schema and renders to Markdown;
3. the full pipeline runs end to end with the mock LLM provider, a hashing embedder and
   `fetch=False`, producing a validated `research-report-v2` report with a verified
   excerpt and no network call;
4. the Streamlit app renders example mode with four tabs and no LLM call.

The test suite is offline for the same reasons: it uses the mock provider and the
hashing embedder, and builds its own temporary index.

## Rebuilding the literature index

The index is **not** committed: it is derived data built from Europe PMC, and it is in
`.gitignore`. Only live reports need it.

```bash
pip install -e ".[embeddings]"
hf auth login        # EmbeddingGemma is gated: accept its terms on the model page first

python scripts/literature_index.py build "MYC AND K562" --max-results 100
python scripts/literature_index.py build \
  "MYC AND (knockdown OR CRISPRi OR depletion OR \"loss of function\" OR inhibition)" \
  --max-results 100
python scripts/literature_index.py build "MYC AND (GYPB OR BLVRB OR HBZ OR ALAS2 OR SLC25A37)" \
  --max-results 100
python scripts/literature_index.py build "MYC AND (VIM OR WDR43 OR RRP1B OR TSR1 OR PSMG1)" \
  --max-results 100

python scripts/literature_index.py search "Does MYC loss drive erythroid differentiation?"
```

Build parameters and defaults:

| Parameter | Value | Where |
|---|---|---|
| Embedding model | `google/embeddinggemma-300m` (gated on Hugging Face) | `src/models/embeddings.py`, `DEFAULT_MODEL_ID` |
| Offline alternative | `--model hashing` (quality is poor; for tests only) | `HashingEmbedder` |
| Index directory | `data/index` (`BIOCOPILOT_INDEX` overrides it) | `scripts/literature_index.py`, `app/resources.py` |
| Index files | `vectors.npy`, `papers.jsonl`, `meta.json` (model id, dim, count) | `src/retrieval/vector_store.py` |
| Vectors | float32, L2-normalised, so a dot product is cosine similarity | `src/models/embeddings.py` |
| Europe PMC endpoint | `https://www.ebi.ac.uk/europepmc/webservices/rest/search`, no key | `src/retrieval/europe_pmc.py` |
| Paging / retry | `cursorMark`, page size up to 1000; retries on 429 and 5xx with backoff | same |
| User agent | `perturbevidence/0.1 (+repository URL)`; `bioresearch-copilot/0.1` before v0.1.2 | same |
| Results per query during a report | 25 | `PipelineConfig.max_results_per_query` |
| Abstracts given to the LLM | 12 (`k`, 4–20 in the sidebar) | `PipelineConfig.k` |
| Genes per direction in queries | 8 | `PipelineConfig.genes_per_group` |
| Abstract truncation in the prompt | 3000 characters | `PipelineConfig.max_abstract_chars` |

During a live report the same four queries are generated automatically from the
prediction, and new papers are used for that report only unless "Save new papers to the
shared index" is on. The index used for the 2026-12-05 runs held 173 papers embedded
with `google/embeddinggemma-300m`; rebuilding it now will return more papers, because
Europe PMC keeps growing.

## Reproducing the prediction itself

The prediction files in `benchmarks/gpu_reference/greedy/` were produced by the Colab
notebook in `notebooks/` on a Tesla T4 with `torch 2.14.1+cu130` and
`transformers 5.24.0`, greedy decoding, `max_new_tokens=50`, control cell index 0 of the
CellGemma `controls_sample.json` K562 controls. Reports record the commit those files
came from, a sha256 for each file, and whether the working tree has modified them since.
Do not regenerate or edit them: the whole provenance chain is anchored to those bytes.

`scripts/check_decoder_signs.py` reproduces the notebook's k562 decoder on CPU and prints
the sign comparison described in [decoder-direction-caveat.md](decoder-direction-caveat.md).

### Experimental full-length generation (v0.1.4)

The Phase 3 runs in `benchmarks/phase3/` are research records, kept apart from the
reference above and never used by the app. Each run directory has a manifest with the
prompt checksum, raw token IDs, termination reason, environment, dtype and checksums. The
decoder analysis can be recomputed offline from the committed token IDs and the cached,
checksum-verified decoder:

```bash
HF_HUB_OFFLINE=1 python scripts/phase3_decoder_analysis.py prefixes --run long8192_mps
python scripts/phase3_decoder_analysis.py compare
```

Regenerating a prediction needs the model weights (about 16 GB, free and ungated) and a
GPU or Apple-silicon machine with enough memory; see
[benchmarks/phase3/README.md](../benchmarks/phase3/README.md). Results from other
hardware or software are not expected to match the committed runs token for token; see
[docs/phase3/findings.md](phase3/findings.md).
