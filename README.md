<p align="center">
  <img src="docs/media/banner.svg" alt="BioResearch Copilot — literature-grounded interpretation of CellGemma perturbation predictions" width="100%">
</p>

<p align="center">
  <img alt="version" src="https://img.shields.io/badge/version-v0.1.1-0b1b33?style=flat-square&labelColor=0b1b33&color=ffffff">
  <img alt="licence" src="https://img.shields.io/badge/licence-Apache--2.0-0b1b33?style=flat-square&labelColor=0b1b33&color=ffffff">
  <img alt="python" src="https://img.shields.io/badge/python-3.10%2B-0b1b33?style=flat-square&labelColor=0b1b33&color=ffffff">
  <img alt="tests" src="https://img.shields.io/badge/tests-473%20passing-0b1b33?style=flat-square&labelColor=0b1b33&color=ffffff">
  <img alt="status" src="https://img.shields.io/badge/status-early--access%20research%20preview-0b1b33?style=flat-square&labelColor=0b1b33&color=ffffff">
</p>

# BioResearch Copilot

**Literature-grounded interpretation of CellGemma perturbation predictions.**

BioResearch Copilot turns a single-cell perturbation prediction into a research report
you can check. It takes CellGemma's predicted response to a gene knockdown, searches
Europe PMC for papers that bear on it, and asks Gemini to write up the agreement, the
tension and the open questions — citing only papers that were actually retrieved, with
every quotation verified against its abstract before you see it.

It is built for computational and wet-lab researchers reading perturbation screens:
people who want to know whether a model's prediction is consistent with what has already
been published, and what experiment would settle it.

**What it is:** a literature-grounded AI research assistant for interpreting cellular
perturbation predictions. **What it is not:** a live virtual-cell simulation platform, and
not a clinically validated tool.

> **Status: early-access research preview.** v0.1.1 has been tested in a private
> Streamlit Community Cloud deployment and is not yet public. The planned public
> deployment offers the **historical example only**; live reports are for private hosted
> use and local installs. For professional or academic research by adults aged 18 or
> over; not for clinical use. Hosted use is governed by [TERMS_OF_USE.md](TERMS_OF_USE.md). Predictions are
> **precomputed**: the app interprets one committed CellGemma prediction (MYC CRISPRi
> knockdown, K562 control cell 0) and does not run CellGemma. Live reports depend on
> external services (Europe PMC, Hugging Face, Gemini) and take several minutes. TPU
> verification of CellGemma is blocked on v6e capacity.

![The app, from the introduction through the four report tabs to live mode](docs/media/demo.gif)

*The historical example, end to end. Full 89-second recording:
[`docs/media/demo.mp4`](docs/media/demo.mp4); narration script and how it was made:
[`docs/media/narration.md`](docs/media/narration.md).*

## What makes a report different from chat output

- **Grounded, not free-form.** Every claim points to a retrieved paper. Citations to
  anything not retrieved are removed before display, and each quotation is checked to
  appear verbatim in that abstract.
- **Prediction and evidence kept apart.** CellGemma's output is shown as the model's
  output. Published findings are shown as published findings, labelled supports,
  contradicts, contextual or inconclusive.
- **Auditable.** Model versions, prompt version and hash, settings, latency, token
  usage, the exact queries run and the validation log travel with every report and every
  export.
- **Honest about its limits.** Known weaknesses — residual direction, the experimental
  decoder, unverified evidence labels — are stated in the app and written into every
  report. See [docs/limitations.md](docs/limitations.md).

## Quickstart

Python 3.12 is recommended. Full instructions for macOS (Apple silicon), Linux and
Windows, with measured disk and memory requirements, are in
[docs/install.md](docs/install.md).

Offline, no API key, no network, no model download:

```bash
git clone https://github.com/Danny4277/bioresearch-copilot && cd bioresearch-copilot
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,app]"
python scripts/verify_offline.py
streamlit run app/streamlit_app.py       # http://localhost:8501, example mode
```

That opens the **historical example**: a complete report generated on 2026-12-05, shown
as recorded with its annotations.

For **live reports** you need your own Gemini API key, the embedding extras, access to
the gated EmbeddingGemma weights, and an internet connection. Each report searches
Europe PMC itself (runtime retrieval), so no literature index needs to be built:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu   # Linux only
pip install -e ".[dev,embeddings,llm,app]"
hf auth login                            # accept embeddinggemma-300m's terms first
export GEMINI_API_KEY=...                # or .streamlit/secrets.toml; never committed
python scripts/doctor.py --network       # checks the setup; no Gemini request
streamlit run app/streamlit_app.py
```

Nothing loads a `.env` file. The app never displays the key. Each Generate press makes exactly
one Gemini request; switching tabs, downloading or re-asking the same question reuses the
report. An index built with `scripts/literature_index.py` can still be used instead of
runtime retrieval (`BIOCOPILOT_RETRIEVAL=index`; see docs/install.md).

Command line, without the app:

```bash
python scripts/research_report.py        # default MYC/K562 question
python scripts/research_report.py "Is MYC required for ribosome biogenesis in K562?" \
  --provider mock                        # dry run: real retrieval, no Gemini request
```

Reports are written to `data/reports/` (git-ignored) as Markdown and JSON. The default
model is `gemini-3.8-flash`; override with `--model` or `BIOCOPILOT_LLM_MODEL`, and the
provider with `BIOCOPILOT_LLM_PROVIDER`. If both `GEMINI_API_KEY` and `GOOGLE_API_KEY`
are set, the SDK uses `GOOGLE_API_KEY`.

## How it works

![System diagram](docs/diagrams/system.svg)

1. **CellGemma** (`google/cellgemma-e4b`) predicted a ranked list of signed gene tokens
   for MYC knockdown in K562. This ran once on a GPU; the outputs are committed.
2. **Europe PMC** supplies candidate papers, from four direction-neutral queries built
   from the prediction.
3. **EmbeddingGemma** (`google/embeddinggemma-300m`) ranks them against the question, a
   context text, neutral gene texts and *contrary probes* that state the opposite of each
   predicted direction.
4. **Gemini** receives the tokens, ranks, context and top-ranked abstracts and answers in
   a fixed JSON schema. **Validation** then strips unknown citations, drops unverifiable
   quotations and checks gene identity and direction.

Generating a report runs steps 2 to 4. CellGemma does not run again. Full description,
trust boundaries and the request-flow diagram: [docs/architecture.md](docs/architecture.md).

## The app

- **Historical example (offline, default)** — the 2026-12-05 report, prompt
  `research-report-v1`, with the annotations added since. Abstracts are removed from the
  committed copy; metadata, links and the short verified excerpts are kept.
- **Live report (shared free-tier key)** — *private hosted deployments and local
  installs; switched off on the public deployment.* Your own question against the same
  precomputed prediction, using the app's own free-tier Gemini key within a small daily
  budget. A report takes several minutes: about a hundred abstracts are fetched from
  Europe PMC and embedded on CPU with EmbeddingGemma (downloaded from Hugging Face), then
  Gemini writes the report. If a literature search fails, the report says its coverage is
  incomplete and is never cached; if no paper is found, Gemini is not called. When it
  fails, the app says which failure it was: established daily exhaustion (with the next
  midnight-Pacific reset), a temporary rate limit (with Gemini's stated delay, if it
  gave one), an unidentified quota error (with no time), or a rejected key.
- **Personal API key** — *private hosted deployments and local installs; switched off on
  the public deployment.* Your own Gemini key in a masked field, held for that browser
  session only and used for that session's requests alone, with its own quota state and no
  fallback to the shared key. The key is sent to the server hosting the app; your own
  project's Google terms and billing apply. See
  [docs/step3-personal-keys.md](docs/step3-personal-keys.md).
- **Hosting limits and cache** — one report generation at a time, a daily request budget
  and a per-session allowance for the shared key, a 2,000-character question limit,
  administrator switches for shared-key and for all generation, and cached reports for the
  suggested questions, labelled as such, with the option of a fresh report instead. See
  [docs/step4-limits-and-cache.md](docs/step4-limits-and-cache.md).
- **Hosting preparation** — a pinned, CPU-only dependency file for Streamlit Community
  Cloud, secrets read from Streamlit's secrets store (template with placeholders only), a
  hosted mode that builds the literature index per report from a bounded Europe PMC search
  and never saves one, lazy model loading, and measured memory and latency.
  See [docs/hosting.md](docs/hosting.md).
- **Deployment testing** — tested privately on Streamlit Community Cloud on 2026-12-10/11:
  time limits for Europe PMC and Gemini, a coverage record on every report, and measured
  stage times and memory. See
  [docs/step6-deployment-testing.md](docs/step6-deployment-testing.md).
- **Install locally** — the quickstart below, inside the app.
- **Tabs** — Report (evidence by label, interpretations, hypotheses, limitations,
  downloads), Publications (cards with links, scores and verified quotes), Prediction
  (ranked tokens, with decoded values in a separate experimental section), Provenance
  (files and checksums, model and prompt versions, latency, tokens, queries, validation).
- **Deep links** — `?mode=example|live|personal|local` and `?tab=Report|Publications|Prediction|Provenance`.

Screenshots (1440 x 1620, captured 2026-12-05 on the v0.1.0 interface):

| | |
|---|---|
| [Overview and modes](docs/screenshots/01-overview.png) | [Report tab](docs/screenshots/02-report.png) |
| [Publications tab](docs/screenshots/03-publications.png) | [Prediction tab](docs/screenshots/04-prediction.png) |
| [Provenance tab](docs/screenshots/05-provenance.png) | [Live mode, no key set](docs/screenshots/06-live-mode.png) |

v0.1.1 access modes and failure panels (captured 2026-12-06): see
[docs/step2-access-modes.md](docs/step2-access-modes.md#screenshots) and, for personal keys,
[docs/step3-personal-keys.md](docs/step3-personal-keys.md).

Earlier captures of the first live Gemini run are kept with that write-up:
[live report](docs/screenshots/live_report_top.png),
[hypotheses](docs/screenshots/live_report_hypotheses.png).

Release materials — the v0.1.0 release notes, draft announcement and checklist, and the
v0.1.1 draft release notes, pre-release review and deployment runbook — are in
[docs/release/](docs/release/).

Live runs are recorded in [docs/step3-live-demo.md](docs/step3-live-demo.md) and
[docs/step4-live-demo.md](docs/step4-live-demo.md), with full exports in
[docs/examples/](docs/examples/).

## Known limitations

The short list; the full one is [docs/limitations.md](docs/limitations.md).

- **No live CellGemma inference.** Every report interprets the same committed prediction
  for one cell.
- **Token directions are residuals** against a dataset-wide mean-shift baseline, not
  changes versus the untreated control.
- **Decoded expression values are experimental.** All 25 decoded residuals disagree in
  sign with their token — a suspected, unconfirmed decoder issue
  ([docs/decoder-direction-caveat.md](docs/decoder-direction-caveat.md)). Since prompt
  `research-report-v2` they are not given to the model.
- **Evidence labels are the model's judgment** and skew generous; a verified excerpt
  shows that the paper says it, not that it supports the claim.
- **Titles and abstracts only**, from the queries that were run.
- **Hosted service limits.** Reports depend on Europe PMC, Hugging Face and Gemini being
  available (a Europe PMC outage of more than four hours was seen in testing). Budgets,
  session allowances and the cache are held in memory and reset whenever the app restarts
  or wakes from sleep; the app restarted twice in about ten hours of testing for reasons
  not established; and the container's memory counter reaches its limit during reports,
  although the app itself peaks at about 1.8 GB. See
  [docs/step6-deployment-testing.md](docs/step6-deployment-testing.md).
- **Live reports are not reproducible word for word.** Europe PMC results, hosted model
  revisions and your environment all change underneath them; the audit trail is what is
  guaranteed, not the text. The stored historical example *is* fixed.

**Privacy.** A live report sends your question, the prediction context and the retrieved
abstracts to the Gemini API. Do not submit patient data, confidential research material
or unpublished findings — see [docs/data-privacy.md](docs/data-privacy.md), which also
summarises Google's data-use terms for free and paid API keys.

## Repository layout

```
app/           streamlit_app.py, views.py, view_models.py, content.py, styles.py,
               resources.py, examples/ (offline historical report)
src/models/    embeddings.py, llm.py
src/retrieval/ europe_pmc.py, vector_store.py
src/pipelines/ perturbation.py, evidence.py, research_pipeline.py, schemas.py,
               validation.py, render.py, examples.py
src/utils/     citations.py, compare.py
scripts/       literature_index.py, research_report.py, verify_offline.py,
               export_example_report.py, check_decoder_signs.py, record_demo.mjs,
               verify_reference_provenance.py
benchmarks/    gpu_reference/ (committed, read-only), tpu_smoke/
NOTICE         third-party attributions (CellGemma repository, Perturb-seq data)
docs/          architecture, reproducibility, limitations, licensing, data-privacy,
               release-checklist, demos, diagrams/, screenshots/, media/, examples/
notebooks/     CellGemma inference (Colab), TPU check
data/          index/ and reports/ (git-ignored)
```

## Development

Branches land on `main` through pull requests. CI (`.github/workflows/ci.yml`) runs
`ruff check`, `ruff format --check` and `pytest` on every pull request and push to
`main`, and must pass before merging.

```bash
pip install -e ".[dev,app]"
ruff check . && ruff format --check . && pytest
python scripts/verify_offline.py
```

[CONTRIBUTING.md](CONTRIBUTING.md) has the house rules — chiefly: do not modify
`benchmarks/gpu_reference/`, do not "fix" the decoder direction, version any prompt
change, and never weaken validation. `src/utils/compare.py` holds the GPU-vs-TPU metrics
(token ids, signed gene overlap, LFC Pearson and MAE), and the tests pin the committed
reference values. Dependencies, the macOS arm64 lock and how to rebuild the literature
index are in [docs/reproducibility.md](docs/reproducibility.md); changes are in
[CHANGELOG.md](CHANGELOG.md).

## Scope

In scope: CellGemma predictions (TPU first, GPU fallback), Europe PMC retrieval with an
embedding index, a validated research-report pipeline, and a Streamlit front end.

Out of scope for now: fine-tuning, authentication, Kubernetes, large-scale drug
screening, multi-omics integration, patient-specific recommendations and multi-agent
orchestration.

## Terms of use

Hosted deployments are governed by [TERMS_OF_USE.md](TERMS_OF_USE.md): professional or
academic research by adults aged 18 or over, no clinical use or medical advice, no
personal, patient, confidential or unpublished information, and the
[Gemma Terms of Use](https://gemma.ai/resources/terms/) and
[Prohibited Use Policy](https://gemma.ai/resources/prohibited-use/), which apply because the
app runs EmbeddingGemma. On a hosted deployment each browser session accepts the terms
before its first live report. The Gemini API's free tier may not be offered to users in the
European Economic Area, Switzerland or the United Kingdom, so the public deployment offers
no live reports; see [docs/data-privacy.md](docs/data-privacy.md). If you install the app
yourself, the third-party terms apply to you directly.

## Licence and third-party terms

Apache-2.0 — see [LICENSE](LICENSE). No model weights and no literature index are
redistributed here. CellGemma and EmbeddingGemma are governed by their own terms, Gemini
by Google's API terms, and Europe PMC content by its publishers' copyright; the review
behind those statements, including a file-by-file redistribution inventory, is in
[docs/licensing.md](docs/licensing.md), with the required attributions in
[NOTICE](NOTICE). The committed reference arrays (one K562 control cell's expression, the
gene axis and the baseline derived from them) come from the CellGemma repository, which
Google distributes under Apache-2.0, and originate in Perturb-seq data published under
CC BY 4.0; `python scripts/verify_reference_provenance.py` re-checks that they still
reproduce from upstream byte for byte.

**Not for clinical use.** This is a research prototype. The CellGemma model card states
that the model must not be used for clinical diagnosis, patient care or medical
decision-making, and nothing produced here is medical advice.

## Resources

- CellGemma: [model card](https://gemma.ai/models/cellgemma/model-card/) ·
  [Hugging Face](https://huggingface.co/google/cellgemma-e4b) ·
  [inference docs](https://gemma.ai/models/cellgemma/inference/)
- EmbeddingGemma: [model page](https://gemma.ai/models/embeddinggemma/) ·
  [Hugging Face](https://huggingface.co/google/embeddinggemma-300m)
- Europe PMC: [site](https://europepmc.org/) ·
  [REST API](https://www.ebi.ac.uk/europepmc/webservices/restfulwebservice)
- Gemini API: [AI Studio](https://aistudio.google.com/)
- TorchTPU: [github.com/google-pytorch/torch_tpu](https://github.com/google-pytorch/torch_tpu)
