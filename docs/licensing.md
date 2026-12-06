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

## Prediction outputs committed here

`benchmarks/gpu_reference/greedy/` holds CellGemma outputs — generated text, decoded
LFC, and run metadata — produced from the model's own sample control cells
(`controls_sample.json`, loaded by the notebook's getting-started code). The model card
does not state a licence or provenance for that sample file, and does not address
redistribution of outputs; the model itself is Apache-2.0 and the Gemma Terms disclaim
rights in outputs for the models they cover. The outputs are small, derived, and
committed so that reports can be reproduced and checked against a fixed artefact. If
Google states conditions on CellGemma outputs or on `controls_sample.json`, this
position should be revisited before any further distribution.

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
