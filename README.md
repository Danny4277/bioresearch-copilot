<p align="center">
  <img src="docs/media/banner.svg" alt="PerturbEvidence — From perturbation predictions to scientific evidence" width="100%">
</p>

<p align="center">
  <img alt="version" src="https://img.shields.io/badge/version-v0.1.4-0b1b33?style=flat-square&labelColor=0b1b33&color=ffffff">
  <img alt="licence" src="https://img.shields.io/badge/licence-Apache--2.0-0b1b33?style=flat-square&labelColor=0b1b33&color=ffffff">
  <img alt="python" src="https://img.shields.io/badge/python-3.12%20recommended-0b1b33?style=flat-square&labelColor=0b1b33&color=ffffff">
  <img alt="platforms" src="https://img.shields.io/badge/platforms-macOS%20%7C%20Linux%20%7C%20Windows-0b1b33?style=flat-square&labelColor=0b1b33&color=ffffff">
  <a href="https://github.com/Danny4277/perturbevidence/actions/workflows/ci.yml"><img alt="CI status" src="https://img.shields.io/github/actions/workflow/status/Danny4277/perturbevidence/ci.yml?branch=main&label=CI&style=flat-square&labelColor=0b1b33"></a>
  <img alt="status" src="https://img.shields.io/badge/status-early--access%20research%20preview-0b1b33?style=flat-square&labelColor=0b1b33&color=ffffff">
</p>

# PerturbEvidence

**From perturbation predictions to scientific evidence.**

> **Formerly BioResearch Copilot.** v0.1.0 was an internal version under that name, and v0.1.1,
> released under that name, was the first publicly tagged release.
> The repository was renamed from `bioresearch-copilot`; GitHub redirects the old address. The
> `BIOCOPILOT_*` settings and the `biocopilot.metrics` log name keep the old name for
> compatibility ([legacy names](docs/install.md#legacy-configuration-names)).

PerturbEvidence is open-source research software for literature-grounded interpretation of
single-cell perturbation predictions using biological foundation models and
retrieval-augmented generation. It takes CellGemma's predicted response to a gene
knockdown, searches Europe PMC for papers that bear on it, ranks them on your computer with
EmbeddingGemma, and asks Gemini to write up the agreement, the tension and the open
questions. Before you see the report, citations to papers that were not retrieved are
removed, quotations are checked word for word against their abstracts, and gene names and
directions are checked against the prediction. The report's prose and scientific
interpretations are the model's and are not independently verified.

It is built for computational and wet-lab researchers reading perturbation screens: people
who want to know whether a model's prediction is consistent with what has already been
published, and what experiment would settle it. **You run it on your own computer, with
your own Gemini API key.**

**What it is:** open-source research software for interpreting one cellular perturbation
prediction against the literature. **What it is not:** a virtual-cell simulator, a general
chatbot, or a clinically validated tool.

> **Status: early-access research preview.** The app interprets **one precomputed**
> CellGemma prediction (MYC CRISPRi knockdown in K562 cells) and does not run CellGemma
> itself. Live reports depend on Europe PMC, Hugging Face and the Gemini API, and take a few
> minutes. For professional or academic research by adults; not for clinical use or medical
> advice. Verification of CellGemma on TPU v6e is pending hardware availability.

![The app, from the introduction through the four report tabs to live mode](docs/media/demo.gif)

*The historical example, end to end. Full recording: [`docs/media/demo.mp4`](docs/media/demo.mp4).*

## What makes a report different from chat output

- **Checked citations and quotations.** Citations to anything not retrieved are removed
  before display, each quotation is checked to appear word for word in its abstract, and
  signed genes are checked against the prediction. The report's prose and interpretations
  are the model's and are not independently verified.
- **Prediction and evidence kept apart.** CellGemma's output is shown as the model's
  output. Published findings are shown as published findings, labelled supports,
  contradicts, contextual or inconclusive.
- **Auditable.** Model versions, prompt version and checksum, settings, timings, token
  usage, the exact queries run, literature coverage and the validation log travel with
  every report and every export.
- **Honest about its limits.** Known weaknesses — residual direction, the experimental
  decoder, labels that are the model's judgment — are stated in the app and written into
  every report ([limitations](docs/limitations.md)).

## Quickstart

| | Needs | Takes |
| --- | --- | --- |
| **Historical example** — read a complete recorded report, offline | Python 3.12, git | 0.44 GB, under a minute to install |
| **Live reports** — ask your own questions | the above, a free Hugging Face account, your own Gemini API key | 1.45–1.85 GB plus a 1.26 GB model download; a few minutes per report |

Sizes were measured on clean installs (macOS on Apple silicon, Linux x86-64, Windows
x86-64); see the [install guide](docs/install.md) for every platform's steps and figures.

**Example only** (macOS or Linux; Windows commands are in the install guide):

```bash
git clone https://github.com/Danny4277/perturbevidence && cd perturbevidence
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,app]"
python scripts/verify_offline.py          # checks the install; no key, no network
streamlit run app/streamlit_app.py        # http://localhost:8501
```

**Live reports:**

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu   # Linux only
pip install -e ".[dev,embeddings,llm,app]"
hf auth login                             # after accepting the EmbeddingGemma terms
export GEMINI_API_KEY=...                 # or .streamlit/secrets.toml, or paste it in the app
python scripts/doctor.py --network        # checks everything; sends no Gemini request
streamlit run app/streamlit_app.py
```

Each report searches Europe PMC itself, so there is no index to build. Nothing loads a
`.env` file, and the app never displays your key or writes it into a report.

**Your key, your terms.** Live reports use your own Gemini API key under your own
agreement with Google. Open-source distribution and your own key do not exempt any use
from Google's terms, including where the Gemini API may be used: check that you are
eligible. Depending on how your Google project is set up, requests may incur charges; on
your own computer the app sets no request limits of its own. With a free-tier key, Google
may use what you send to improve its products. **Do not put patient information or
confidential or unpublished research in a question.** Details:
[data-privacy.md](docs/data-privacy.md).

### Learn it

- **[Tutorial](docs/tutorial.md)** — the historical example, an offline check, a dry run
  without Gemini, and your first live report, with how to read a report critically.
- **[Install guide](docs/install.md)** — platforms, measured requirements, credentials and
  the two ways of retrieving literature.
- **[Troubleshooting](docs/troubleshooting.md)** — every message the app shows, and what
  to do.

## How it works

![System diagram](docs/diagrams/system.svg)

1. **CellGemma** (`google/cellgemma-e4b`) predicted a ranked list of signed gene tokens
   for MYC knockdown in K562. This ran once on a GPU; the outputs are committed with their
   checksums.
2. **Europe PMC** supplies candidate papers from four direction-neutral queries built from
   the prediction (your question is not sent to Europe PMC).
3. **EmbeddingGemma** (`google/embeddinggemma-300m`) ranks them on your computer against
   the question, a context text, neutral gene texts and *contrary probes* that state the
   opposite of each predicted direction.
4. **Gemini** receives the tokens, ranks, context and top-ranked abstracts and answers in
   a fixed JSON schema. **Validation** then removes unknown citations, drops unverifiable
   quotations and checks gene identity and direction.

Generating a report runs steps 2 to 4. Architecture, trust boundaries and the request
flow: [architecture.md](docs/architecture.md).

## Measured results

From the private test deployment (2026-12-10 and 11, since discontinued; a Linux container with a 3 GB memory
limit, running the same retrieval as a local install). **Live Gemini results** —
full-coverage reports, each ranking 98 papers:

| | Europe PMC search | Embedding | Gemini | End to end | Excerpts verified |
| --- | --- | --- | --- | --- | --- |
| Shared key, cold start | 35.8 s | 26.9 s | 59.3 s | 151 s | 2 of 2 |
| Personal key, cold start | 20.8 s | 42.9 s | 45.1 s | 110 s | 3 of 3 |
| Shared key, next report | 24.4 s | 41.8 s | 130.8 s | 198 s | 3 of 3 |

The app process peaked at 1.68–1.78 GB of resident memory in these reports (the
container's own counter, which also counts file cache, reached its 3 GB limit; there was no
confirmed out-of-memory restart). Gemini took between 45 s and 230 s per request across all
testing.

**Mock result** (no Gemini; macOS on Apple silicon, 2026-12-11): a command-line dry run with
real Europe PMC retrieval and EmbeddingGemma ranked 98 papers in 55 s with a peak of
1.07 GB. **Offline checks**: the test suite, `verify_offline.py` and `doctor.py` pass on
clean macOS, Linux and Windows installs.

## The app

- **Historical example (offline, default)** — a complete report recorded on 2026-12-05
  with `gemini-3.8-flash`, shown as recorded with notes added since. Its abstracts are
  removed; metadata, links and the short verified excerpts are kept.
- **Live report (Gemini)** — your own question about the same prediction, with the key
  from your environment or `.streamlit/secrets.toml`.
- **Personal API key** — paste a key for one browser session; it is held in memory only,
  never stored, logged or exported, and a failure never falls back to another key.
- **Install locally** — the setup steps, inside the app.
- **Report tabs** — Report (evidence by label, interpretations, hypotheses, limitations,
  downloads), Publications (cards with links, scores and verified quotes), Prediction
  (ranked tokens; decoded values in a separate experimental section), Provenance (files
  and checksums, model and prompt versions, timings, tokens, queries, coverage,
  validation).
- **Safeguards** — one report at a time; timeouts and bounded retries for Europe PMC and
  Gemini; a clear message for each failure (quota used up, rate limit, rejected key,
  incomplete literature coverage) saying whether anything was sent; switches to turn
  generation off.

The app can also be deployed for other people, with a terms-of-use step, shared-key
limits and a report cache: see [hosting.md](docs/hosting.md). Whoever deploys it takes on
the obligations that brings.

Screenshots: [overview](docs/screenshots/01-overview.png) ·
[report](docs/screenshots/02-report.png) · [publications](docs/screenshots/03-publications.png) ·
[prediction](docs/screenshots/04-prediction.png) · [provenance](docs/screenshots/05-provenance.png)
(captured on the v0.1.2 interface). Recorded live runs, with full exports:
[docs/examples/](docs/examples/).

## Known limitations

The short list; the full one is [limitations.md](docs/limitations.md).

- **No live CellGemma inference.** Every report interprets the same committed prediction
  for one cell. Since v0.1.4 the repository also holds an experimental, locally generated
  full-length prediction for the same cell ([Phase 3 findings](docs/phase3/findings.md));
  the application does not use it, and does not generate or import predictions.
- **Token directions are residuals** against a dataset-wide mean-shift baseline, not
  changes versus the untreated control.
- **The prediction is a short list: 25 genes** (a 50-token generation budget), so it covers
  only the top of CellGemma's ranked output.
- **Decoded expression values are experimental.** All 25 decoded residuals of the
  committed prediction disagree in sign with their token. A real full-length prediction
  (v0.1.4) supports truncation as the cause: decoded inside that 512-entry list, the top
  25 entries agree 25 of 25. The decoder is still not validated: agreement falls to zero in
  the bottom quarter of each list, and no decoded value has been compared with measured
  expression ([decoder-direction-caveat.md](docs/decoder-direction-caveat.md)). Decoded
  values are not given to the model.
- **Evidence labels are the model's judgment** and skew generous; a verified excerpt shows
  that the paper says it, not that it supports the claim.
- **Titles and abstracts only**, from the queries that were run, and only as complete as
  Europe PMC's answers (each report records its coverage).
- **Live reports are not reproducible word for word.** Europe PMC results and model
  revisions change; the audit trail is what is guaranteed, not the text. The historical
  example *is* fixed.

## Citing

If you use PerturbEvidence in your research, cite it with the metadata in
[CITATION.cff](CITATION.cff) (GitHub's "Cite this repository" button reads it). v0.1.1, the
first publicly tagged release, was released as *BioResearch Copilot*: cite it under that name
(v0.1.0 was an internal version and was never tagged). Cite the
papers a report relies on directly, and CellGemma, EmbeddingGemma and Europe PMC as their
own pages ask.

## Contributing and security

Bug reports, documentation fixes and careful contributions are welcome: see
[CONTRIBUTING.md](CONTRIBUTING.md), whose first rule is that nothing in the interface or a
report may overstate the evidence. Report vulnerabilities privately, as described in
[SECURITY.md](SECURITY.md). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Repository layout

```
app/           Streamlit app: streamlit_app.py, views.py, view_models.py, content.py,
               access.py, limits.py, hosting_mode.py, resources.py, terms.py,
               examples/ (the historical report)
src/models/    embeddings.py, llm.py, api_errors.py
src/retrieval/ europe_pmc.py, vector_store.py
src/pipelines/ perturbation.py, evidence.py, research_pipeline.py, schemas.py,
               validation.py, render.py, examples.py
scripts/       doctor.py, verify_offline.py, research_report.py, literature_index.py,
               verify_reference_provenance.py, and release and measurement tools
benchmarks/    gpu_reference/ (the committed prediction; read-only), tpu_smoke/
docs/          tutorial, install, troubleshooting, architecture, limitations,
               data-privacy, licensing, hosting, examples/, diagrams/, media/
notebooks/     CellGemma inference (Colab), TPU check
data/          index/ and reports/ (git-ignored)
```

## Licence and third-party terms

Apache-2.0 — see [LICENSE](LICENSE). No model weights, literature index or credentials are
distributed here. CellGemma and EmbeddingGemma are governed by their own terms (you accept
the Gemma Terms of Use and its Prohibited Use Policy when you download EmbeddingGemma),
the Gemini API by Google's API terms, and Europe PMC content by its publishers' copyright.
Exports of your own live reports contain full abstracts: keep them for your research and
clear them before republishing. The review behind these statements, including a
file-by-file inventory, is in [licensing.md](docs/licensing.md); required attributions are
in [NOTICE](NOTICE).

PerturbEvidence is an independent research project, not affiliated with, sponsored by
or endorsed by Google, EMBL-EBI or Hugging Face.

**Not for clinical use.** The CellGemma model card states that the model must not be used
for clinical diagnosis, patient care or medical decision-making, and nothing produced here
is medical advice. Deployments for other people are governed by
[TERMS_OF_USE.md](TERMS_OF_USE.md).

## Resources

- CellGemma: [model card](https://gemma.ai/models/cellgemma/model-card/) ·
  [Hugging Face](https://huggingface.co/google/cellgemma-e4b) ·
  [inference docs](https://gemma.ai/models/cellgemma/inference/)
- EmbeddingGemma: [model page](https://gemma.ai/models/embeddinggemma/) ·
  [Hugging Face](https://huggingface.co/google/embeddinggemma-300m)
- Europe PMC: [site](https://europepmc.org/) ·
  [REST API](https://europepmc.org/RestfulWebService)
- Gemini API: [Google AI Studio](https://aistudio.google.com/) ·
  [Gemini API terms](https://aistudio.google.com/docs/terms) ·
  [Google APIs Terms of Service](https://developers.google.com/terms)
