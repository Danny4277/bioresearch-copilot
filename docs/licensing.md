# Licences, third-party terms and what this repository redistributes

Reviewed on 2026-12-05 for the v0.1.0 release. Each claim below names the page it came
from. This is a record of what those pages say, not legal advice.

## This project

Apache-2.0 (`LICENSE`, `pyproject.toml`). It bundles no third-party model weights and no
Europe PMC bulk content.

## Models

### CellGemma (`google/cellgemma-e4b`)

- The Hugging Face model card gives the licence as **Apache-2.0**, and the card body
  links to the same: <https://huggingface.co/google/cellgemma-e4b>. The card describes
  the model as built on Gemma 4 E4B.
- The card states the model "is intended strictly for research purposes and must not be
  used for clinical diagnosis, patient care, or medical decision-making"
  (<https://huggingface.co/google/cellgemma-e4b>).
- The card does **not** state who owns model outputs, whether outputs may be
  redistributed, or any attribution requirement for outputs. The Gemma Terms of Use,
  which govern other Gemma models, say "Google claims no rights in Outputs you generate
  using Gemma" and that outputs "are not deemed Model Derivatives"
  (<https://gemma.ai/resources/terms/>); note that the appendix of those terms lists
  Gemma 1–3n and EmbeddingGemma but **not** CellGemma, and points to the Gemma 4 licence
  for Gemma 4. We therefore rely on the Apache-2.0 statement on the model card for
  CellGemma, and note the discrepancy rather than assuming it away.
- Weights are not redistributed here. Only outputs are: see below.

### EmbeddingGemma (`google/embeddinggemma-300m`)

- Licence is **"gemma"**, under the Gemma Terms of Use
  (<https://huggingface.co/google/embeddinggemma-300m>, <https://gemma.ai/resources/terms/>).
- The repository is **access-controlled**: "This repository is publicly accessible, but
  you have to accept the conditions to access its files and content"
  (<https://huggingface.co/google/embeddinggemma-300m>). Users must accept the terms and
  authenticate (`hf auth login`) before first use. The project documents this rather than
  bundling the weights.
- Prohibited uses are set out in the Gemma Prohibited Use Policy
  (<https://ai.google.dev/gemma/prohibited_use_policy>).
- The Gemma Terms place conditions on **distributing** Gemma or model derivatives
  (pass on the terms, keep the use restrictions enforceable, mark modified files, include
  a notice file). This project distributes neither, so those conditions are not triggered;
  they would apply to anyone who forks it and ships weights.

### Gemini API

- Reports are generated through the `google-genai` SDK against the Gemini API. Use is
  governed by Google's API terms, which the user accepts when they obtain their own API
  key. The project ships no key and makes no call without one.

## Literature content (Europe PMC)

- Europe PMC states that material is "provided by the respective publishers or authors",
  that "almost all of it is protected by U.K. and/or foreign copyright laws", and that
  "the respective copyright holders retain rights for reproduction, redistribution and
  reuse" (<https://europepmc.org/Copyright>).
- Automated bulk retrieval from the website is prohibited; the REST API is one of the
  services explicitly provided for automated retrieval
  (<https://europepmc.org/Copyright>, <https://europepmc.org/developers>). This project
  uses only the REST search endpoint, at most 25 results per query, with an identifying
  user agent.
- Neither page states a numeric rate limit or an attribution requirement for metadata.
  We therefore keep request volume low by design and cite every paper with its title,
  authors, journal, year and identifiers.

**What this repository holds.** The local index (`data/index`) is **not** committed: it is
git-ignored derived data. The committed historical example
(`app/examples/myc_k562_step3_report.json`) has **all abstracts removed**; it keeps
bibliographic metadata, links, identifiers, retrieval scores, and the short verbatim
excerpts the report quotes (one or two sentences each, each shown with its citation).
Those excerpts are short quotations used for citation and verification. The same applies
to the Markdown reports in `docs/examples/`. A test asserts that the committed example
carries no abstracts.

## Asset inventory: what is committed, and under what

Reviewed file by file. "Original" means written for this project and covered by its
Apache-2.0 licence. "Derived from third-party" means it was produced by, or extracted
from, someone else's model or data, and this project's licence cannot grant rights over
the underlying material.

| Asset | Origin | Status |
|---|---|---|
| `src/`, `app/`, `scripts/`, `tests/`, docs, diagrams, screenshots | Original | Apache-2.0, clear |
| `benchmarks/gpu_reference/*/generated_text.txt`, `drug_response.txt` | CellGemma **output** (ranked gene tokens) | Derived; see "Model outputs" below |
| `benchmarks/gpu_reference/*/predicted_expr.npy`, `predicted_lfc.npy` | CellGemma output through the ExpressionDecoder, 18,238 float32 each | Derived; same analysis |
| `benchmarks/gpu_reference/k562_baseline.npy` | `max(0, control + mean_delta_global)`: a function of the model's shipped `mean_delta_global.json` **and** the control cell | Derived from third-party model assets **and** third-party data |
| `benchmarks/gpu_reference/greedy/control_expr.npy`, `sampled/control_expr.npy` | **Measured** expression of one K562 control cell, read from CellGemma's `controls_sample.json` | Derived from third-party data — **unresolved** |
| `benchmarks/gpu_reference/genes.npy` | The 18,238-symbol gene axis of that dataset (HGNC symbols in dataset order) | Gene symbols are facts, but the *ordered list* is taken from a third-party file — low risk, see below |
| `benchmarks/tpu_smoke/tpu_smoke.json` | Original timing output | Apache-2.0, clear |
| `app/examples/*.json`, `docs/examples/*.md` | Gemini output, plus third-party bibliographic metadata and short verbatim quotations from abstracts | Mixed; see "Publication quotations" |
| `notebooks/01_cellgemma_inference.ipynb` | Adapted from Google's published CellGemma inference notebook | Derived from third-party code — **check before publication** |
| `docs/screenshots/*.png` | Screenshots of this app, which display the above | Inherit the status of what they show |

### Model outputs (generated text, predicted expression, LFC)

The CellGemma card gives the model as Apache-2.0 and says nothing about outputs. The
Gemma Terms, which cover other Gemma models, say "Google claims no rights in Outputs you
generate using Gemma" and that outputs "are not deemed Model Derivatives"
(<https://gemma.ai/resources/terms/>) — but their appendix does not list CellGemma.
So the most directly applicable statement (Apache-2.0 on the card) does not address
outputs, and the statement that does address outputs does not clearly cover this model.
**Assessment: low risk, not certain.** Nothing in either document asserts a claim over
outputs; neither grants redistribution in so many words.

### Control-cell expression (`control_expr.npy`, and `k562_baseline.npy` through it)

This is the one genuinely open question. These arrays are **measured data**, not model
output: the expression profile of a single K562 control cell, read from
`controls_sample.json`, a file distributed with CellGemma for its getting-started code.
The model card does not name that file, give its licence, or state its provenance. The
underlying measurements come from publicly available CRISPRi screens (the card names
Nadig & Replogle Perturb-seq among its fine-tuning data), but **public availability is
not a licence**: those screens have their own terms, which we have not established, and
the card's statement that "all fine tuning perturbation datasets are publicly available"
is a statement about access, not about redistribution.

**Status: unresolved. This is a public-release blocker for these two files.**

Resolution options, in order of preference:

1. **Establish the terms.** Identify the source dataset and its licence (many
   single-cell atlases are CC-BY, which would permit redistribution with attribution).
   If CC-BY or similar, add the attribution and close this out.
2. **Stop committing the arrays and fetch them at run time.** The notebook already loads
   `controls_sample.json` from Hugging Face; a small script could reconstruct
   `control_expr.npy` and `k562_baseline.npy` locally, with their sha256 checksums
   committed so provenance still verifies. Cost: the committed reference stops being
   self-contained, and offline verification would need the checksums only, not the
   arrays.
3. **Commit only the 25 values the reports use**, plus checksums of the full arrays.
   That is a very small extract of a single cell, far easier to defend, and enough for
   everything the app displays.

Option 2 or 3 keeps the audit trail. Until one is done, the repository should stay
private, or these two files should be removed from the published tree.

### Gene list (`genes.npy`)

18,238 HGNC gene symbols in the dataset's own order. The symbols themselves are facts
and not protectable individually; the ordered list is a thin extract of a third-party
file. **Assessment: low risk**, and it is replaceable by regenerating the order from the
same public source if ever challenged.

### Notebook

`notebooks/01_cellgemma_inference.ipynb` is adapted from Google's published CellGemma
inference notebook. Before publication, confirm which parts are copied, keep the
upstream attribution and link, and state the upstream licence in the notebook's first
cell. **Status: to check before publication.**

### Publication quotations

The committed example and the Markdown reports contain short verbatim quotations from
Europe PMC abstracts — one or two sentences each, each shown with its citation,
identifiers and a link to the source. Europe PMC states that copyright holders retain
reproduction and redistribution rights (<https://europepmc.org/Copyright>), so these are
short quotations used for citation and verification rather than redistributed abstracts.
Full abstracts are stripped from everything committed, and a test enforces that.
**Assessment: low risk**; a reviewer who disagrees can remove the excerpts from the
committed example at the cost of making it less useful.

### Summary for the release checklist

| Item | Verdict |
|---|---|
| Original code and documentation | Clear (Apache-2.0) |
| CellGemma generated text, predicted expression, LFC | Low risk, terms silent on outputs |
| `genes.npy` | Low risk |
| Publication excerpts (no full abstracts) | Low risk |
| Notebook adapted from Google's | Attribution to confirm before publication |
| `control_expr.npy`, `k562_baseline.npy` | **Unresolved — blocks public release** |

Unresolved items are acceptable while the repository is private. They must be closed, or
the files removed, before it is made public.

## Git history

The history was reviewed for material removed from the current tree (2026-12-05):

- No file has ever been deleted in any commit (`git log --diff-filter=D` is empty), so
  nothing sensitive is hiding in an earlier revision of a path that no longer exists.
- No credential patterns appear in any commit's content (`git log -p --all` scanned for
  API-key, Hugging Face token, OpenAI-style key and private-key headers; the only match
  is the regex inside the test that checks for them).
- `.env` has never been tracked; only `.env.example`, which has an empty key field.
- The committed example report has carried **zero** non-empty abstracts in every commit
  it has existed in, not just the current one.
- The largest blob ever committed is `genes.npy` (1.0 MB); no model weights, index or
  dataset has ever been added and later removed.
- Notebook outputs contain no key-like strings and no embedded images.

## Training data named by the model card

CellGemma's card names, among others, CZ CELLxGENE Discover and the Human Cell Atlas,
scBaseCount, Tahoe-100M, SciPlex 3, LINCS L1000, the Norman combinatorial CRISPRa screen,
the Nadig & Replogle Perturb-seq CRISPRi screens (HepG2, Jurkat, K562, RPE1) and the
Virtual Cell Challenge, and says "All fine tuning perturbation datasets are publicly
available" (<https://huggingface.co/google/cellgemma-e4b>). This project does not
redistribute any of those datasets.

## Software dependencies

Read from the installed package metadata of the versions in
`requirements-lock-arm64.txt`: Streamlit, Requests, sentence-transformers and google-genai
are Apache-2.0; pandas is BSD-3-Clause; NumPy declares
`BSD-3-Clause AND 0BSD AND MIT AND Zlib` and more; Altair is classified as a BSD licence;
Pydantic, pytest and ruff are MIT. None is vendored into this repository; all are
installed from PyPI. Re-read them with
`python -c "from importlib.metadata import metadata; print(metadata('streamlit')['License-Expression'])"`.

## Before publishing

The release checklist ([release-checklist.md](release-checklist.md)) repeats the checks
that matter here: no credentials in the tree or in exports, no abstracts in committed
examples, no model weights, no index, and the model-terms statements above still true.
