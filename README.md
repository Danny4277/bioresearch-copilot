# BioResearch Copilot

An MVP research assistant that combines **CellGemma** single-cell perturbation
predictions with literature retrieval from **Europe PMC**, answering questions
with cited sources.

> Status: Step 4 — Streamlit app (in review). Step 3 research reports were verified live
> with Gemini ([demo record](docs/step3-live-demo.md)). CellGemma TPU verification is
> waiting on v6e capacity.

## Scope (MVP)

In scope:
- CellGemma inference (TPU first, with a GPU fallback)
- Europe PMC retrieval + embedding-based vector store
- A research pipeline that grounds LLM answers in retrieved, cited papers
- A Streamlit front end

Deliberately out of scope for now: fine-tuning, user authentication,
Kubernetes, large-scale drug screening, multi-omics integration,
patient-specific recommendations, complex multi-agent orchestration.

## Layout

```
notebooks/   exploratory notebooks (CellGemma inference, TPU check, RAG)
src/models/      embeddings.py, llm.py
src/retrieval/   europe_pmc.py, vector_store.py
src/pipelines/   perturbation.py, evidence.py, research_pipeline.py,
                 schemas.py, validation.py, render.py, examples.py
src/utils/       citations.py, compare.py
scripts/         literature_index.py, research_report.py,
                 export_example_report.py, check_decoder_signs.py
app/         streamlit_app.py, views.py, view_models.py, resources.py,
             examples/ (offline historical report)
data/        examples/ and predictions/ (large files are git-ignored)
benchmarks/  tests/  docs/
```

CellGemma inference lives in `src/models/` apart from the app so it can be
reused by later projects.

## Roadmap

1. **Setup** — repo skeleton, official CellGemma notebook, TPU diagnostic
2. CellGemma inference on TPU, verified cell by cell (GPU fallback kept)
3. Europe PMC retrieval + vector store
4. Research pipeline with citations
5. Streamlit app

## Resources

- CellGemma model card: https://gemma.ai/models/cellgemma/model-card/
- CellGemma on Hugging Face: https://huggingface.co/google/cellgemma-e4b
- CellGemma inference docs: https://gemma.ai/models/cellgemma/inference/
- Official inference notebook: https://colab.research.google.com/github/google-gemma/docs/blob/main/docs/notebooks/cellgemma-inference.ipynb
- TorchTPU: https://github.com/google-pytorch/torch_tpu
- EmbeddingGemma: https://gemma.ai/models/embeddinggemma/
- Europe PMC REST API: https://www.ebi.ac.uk/europepmc/webservices/restfulwebservice

## Literature retrieval (Step 2)

`src/retrieval/europe_pmc.py` searches Europe PMC (titles + abstracts),
`src/models/embeddings.py` embeds them, `src/retrieval/vector_store.py` stores and
searches them, and `src/utils/citations.py` formats numbered references.

```bash
python scripts/literature_index.py build "MYC AND K562 AND erythroid" --max-results 100
python scripts/literature_index.py search "Does MYC loss drive erythroid differentiation?"
```

The default embedder is EmbeddingGemma (`google/embeddinggemma-300m`). It is gated:
accept its license on Hugging Face, run `hf auth login`, and
`pip install -e ".[embeddings]"`. `--model hashing` runs offline with a crude
built-in embedder (fine for testing the plumbing, not for real retrieval).
Indexes are written to `data/index/` (git-ignored).

## Research reports (Step 3)

`scripts/research_report.py` turns a CellGemma prediction into a structured,
cited report. The initial demonstration uses the committed MYC CRISPRi knockdown
prediction in K562 (`benchmarks/gpu_reference/greedy`, read-only); the
Panobinostat drug prediction is not used.

1. **Prediction** (`src/pipelines/perturbation.py`): genes, directions, ranks and
   decoded LFC come straight from the run files, with context (cell line, CRISPRi
   knockdown, cell index) and provenance (accelerator, decoding, source commit, file
   hashes, precomputed vs live).
2. **Retrieval** (`src/pipelines/evidence.py`): Europe PMC queries pair the target
   with the predicted genes but never with the predicted direction. Ranking uses the
   question, neutral texts, and *contrary probes* that state the opposite of each
   predicted direction, so disagreeing papers are retrieved as well. New papers are
   added to the existing index.
3. **Synthesis** (`src/models/llm.py`): the LLM returns JSON matching `LLMReport`
   (`src/pipelines/schemas.py`): published evidence (each labelled supports,
   contradicts, contextual or inconclusive, with verbatim excerpts), interpretations,
   hypotheses and limitations. Abstracts are passed as untrusted, tagged data.
4. **Validation** (`src/pipelines/validation.py`): cited IDs must be retrieved
   papers; excerpts must occur in the cited abstract (items without one are
   dropped); PMIDs/DOIs not retrieved are removed; signed genes must match the
   prediction's genes and directions. References are generated from the retrieved
   records, never by the LLM.

Every report records the requested and returned model version, prompt version,
settings, token usage, retrieval queries and scores, and all validation issues. API
errors, invalid output and empty retrieval give a report with a non-`complete`
status instead of a crash.

### Live demo with Gemini

```bash
pip install -e ".[embeddings,llm]"     # arm64 Python on Apple silicon
export GEMINI_API_KEY=...              # never commit it; see .env.example
python scripts/research_report.py      # default MYC/K562 question
python scripts/research_report.py "Is MYC required for ribosome biogenesis in K562?"
```

The default model is `gemini-3.8-flash`; override with `--model` or
`BIOCOPILOT_LLM_MODEL` (provider: `BIOCOPILOT_LLM_PROVIDER`). If both
`GEMINI_API_KEY` and `GOOGLE_API_KEY` are set, the SDK uses `GOOGLE_API_KEY`.
`--no-fetch` uses only the existing index; `--provider mock` runs offline without
an LLM. Reports are written to `data/reports/` (git-ignored) as Markdown and JSON.

The first live run, its token usage and the known evidence-labeling limitations
(relationship labels are unverified LLM judgments; a verified excerpt is not proof
of support) are recorded in [docs/step3-live-demo.md](docs/step3-live-demo.md).

## Streamlit app (Step 4)

```bash
pip install -e ".[embeddings,llm,app]"   # arm64 Python on Apple silicon
streamlit run app/streamlit_app.py       # opens http://localhost:8501
```

- **Historical example (offline, default):** the first live Gemini report
  (2026-12-05, prompt `research-report-v1`), shown as recorded with its annotations.
  No API key, network or model download is needed. Abstracts are removed from the
  committed example (`app/examples/`); bibliographic metadata, links and the short
  verified excerpts are kept.
- **Live report (Gemini):** set `GEMINI_API_KEY` in the shell that starts Streamlit.
  The key is never shown or entered in the app. Each Generate press makes one Gemini
  request. The report stays in the browser session, so switching tabs, downloading or
  asking the same question again does not call Gemini again.
- **Precomputed predictions only:** every question uses the committed MYC CRISPRi
  knockdown prediction for K562 cell 0. A question changes which papers are retrieved
  and how the report is written. It never creates a new cellular prediction.
- **Tabs:** Report (evidence by label, interpretations, hypotheses, limitations,
  warnings, JSON/Markdown downloads), Publications (cards with links and verified
  quotes), Prediction (ranked tokens; decoded values in a separate experimental
  section), Provenance (prediction files, model versions, latency, tokens, queries,
  validation).
- **Shared index:** new Europe PMC papers are used for the current report only.
  Saving them to `data/index` is an opt-in toggle.
- Deep links: `?mode=example|live` and `?tab=Report|Publications|Prediction|Provenance`.

Screenshots: [report](docs/screenshots/example_report.png),
[publications](docs/screenshots/example_publications.png),
[prediction](docs/screenshots/example_prediction.png),
[provenance](docs/screenshots/example_provenance.png),
[live mode without a key](docs/screenshots/live_no_key.png),
[live report](docs/screenshots/live_report_top.png).

The app was run live against Gemini on 2026-12-05, the first run of prompt
`research-report-v2`. That run, the checks made on it and its scientific
limitations are recorded in [docs/step4-live-demo.md](docs/step4-live-demo.md),
with the full export in
[docs/examples/step4_live_streamlit_report.md](docs/examples/step4_live_streamlit_report.md).

### Known limitations

- **Token directions are residuals.** A `+`/`-` token is CellGemma's predicted residual
  relative to the dataset-wide mean-shift baseline, not necessarily a change versus the
  untreated control.
- **Decoded values are experimental.** The official notebook's decoder gives residuals
  with the opposite sign to every token, a suspected but unconfirmed encoding issue
  ([decoder-direction-caveat.md](docs/decoder-direction-caveat.md)). Since prompt
  `research-report-v2`, decoded values are not given to the LLM.
- **Evidence labels are the LLM's judgment.** A verified excerpt shows that the paper
  says it, not that it supports the claim ([details](docs/step3-live-demo.md)).

## Development

Work happens on branches and lands on `main` through pull requests. CI
(`.github/workflows/ci.yml`) runs `ruff check`, `ruff format --check` and
`pytest` on every pull request and push to `main`; it must pass before merging.

```bash
pip install -e ".[dev,app]"
ruff check . && ruff format --check . && pytest
```

`src/utils/compare.py` holds the GPU-vs-TPU metrics (token IDs, signed gene
overlap, LFC Pearson and MAE). `benchmarks/gpu_reference/` is the committed
Colab T4 reference and must not be modified; the tests pin its values.

## License

Apache License 2.0 — see [LICENSE](LICENSE). CellGemma model weights are
governed by their own terms on the model card, not by this license.
