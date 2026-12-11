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
  a notice file). The **repository** distributes neither, so those conditions are not
  triggered by it; they would apply to anyone who forks it and ships weights.
- **A public deployment is different** (re-read 2026-12-11, terms last modified
  1 April 2026). The terms define Distribution to include "making Gemma or its
  functionality available as a hosted service via API, web access, or any other electronic
  or remote means ('Hosted Service')", and require that the section 3.2 use restrictions be
  included "as an enforceable provision in any agreement (e.g., license agreement, terms of
  use, etc.) governing the use", with notice to users. The Notice-file condition excludes
  Hosted Services. The app runs EmbeddingGemma on its server to rank abstracts; under the
  conservative reading a hosted deployment, public or private, is a Hosted Service.
- **How v0.1.1 meets this.** [`TERMS_OF_USE.md`](../TERMS_OF_USE.md) governs every hosted
  deployment. Its section 5 makes the section 3.2 restrictions a condition of use: no use
  of the app or its outputs for the restricted uses in the Gemma Prohibited Use Policy
  (incorporated by reference, linked with its date) or in violation of applicable law. It
  links the Gemma Terms of Use with their date and gives notice that EmbeddingGemma is
  provided under them. Each browser session on a hosted deployment must tick an acceptance
  box before its first live report, checked on the server (`app/terms.py`,
  `tests/test_terms.py`); the terms are readable on every page. The public deployment
  offers the historical example only and never loads EmbeddingGemma, so in practice the
  Gemma conditions bite on private hosted deployments with live reports.
- **Open points.** Section 3.1 asks for "a copy of this Agreement" to be given to third-party
  recipients and does not say whether a link suffices or whether hosted-service users are
  recipients; the terms link the official text rather than reproducing Google's documents.
  Adding verbatim copies (for example under `docs/third-party-terms/`) is the owner's
  decision. The CellGemma weights are not run by the app, and CellGemma is not in the Gemma
  Terms' appendix.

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

**What the hosted app shows.** Unlike the repository, a live report in the hosted app — on
screen, in its JSON and Markdown exports, and when served from the cache to another visitor
of the same suggested question — carries the retrieved abstracts as Europe PMC returned them,
each with its citation and link. They are retrieved through the REST API for the visitor's
own question and are not stored beyond the in-memory cache (at most 20 reports for
24 hours).

### Abstracts: rights review for v0.1.1 (2026-12-11)

Europe PMC's copyright page (read 2026-12-11) says the material it serves "is provided by
the respective publishers or authors", that almost all of it is protected by copyright,
that "the respective copyright holders retain rights for reproduction, redistribution and
reuse", and that reuse beyond fair use "requires the written permission of the copyright
owners". Content served through its REST, SOAP and OAI services is described as distributed
under Creative Commons or similar licences that differ article by article. The EMBL-EBI
terms of use (revised 14 October 2026) add no restrictions of their own but leave
third-party rights in place and expect attribution. **API access is therefore not treated
as a grant to redistribute abstracts.**

| Where | What it holds | Assessment |
| --- | --- | --- |
| Literature index (`data/index`) | never committed (git-ignored; no index file has ever been tracked) | clear |
| Historical example `app/examples/*.json` | metadata, links, identifiers; 12 `abstract` fields, all empty; 5 verbatim excerpts of 190–256 characters, one sentence each, with citation | short quotations for citation and verification; low risk |
| `docs/examples/*.md` | the same 5 excerpts, plus one of 90 characters; no abstracts | low risk |
| Screenshots and demo recording | titles, authors, links and the same one-sentence excerpts (checked visually) | low risk |
| Tests | synthetic abstracts written for the tests | clear |
| **Hosted live reports and their exports** | full abstracts, to the visitor who asked and, through the cache, to later visitors of the same suggested question | **unresolved for public use**; see below |

**Public deployment.** The v0.1.1 public configuration offers the historical example only, so
no full abstract is served or exported publicly; only the short excerpts above are.

**Private hosted use.** Full abstracts are shown and exported to the people the owner admits,
for checking a report against its sources. Whether serving them to invited users, and
re-serving them from the cache, stays within fair dealing or each article's licence is not
established here. Options for the owner, none implemented: keep live use to the owner; strip
abstracts from exports and the shared cache (a report-schema change); or serve abstracts
only where an article's licence permits (Europe PMC reports a licence per article). Any of
these would leave retrieval, ranking and the abstracts given to Gemini unchanged.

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
| `benchmarks/gpu_reference/k562_baseline.npy` | `max(0, control + mean_delta_global)`: a function of the model's shipped `mean_delta_global.json` **and** the control cell | Apache-2.0 upstream; attributed in `NOTICE` |
| `benchmarks/gpu_reference/greedy/control_expr.npy`, `sampled/control_expr.npy` | **Measured** expression of one K562 control cell, byte-identical to `cells[0]` of the `k562` entry of CellGemma's `controls_sample.json` | Apache-2.0 upstream, CC BY 4.0 at the origin dataset; attributed in `NOTICE` — **resolved**, see below |
| `benchmarks/gpu_reference/genes.npy` | The 18,238-symbol gene axis of that dataset (HGNC symbols in upstream order) | Same grant as above; symbols are facts in any case — low risk |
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

This was the one open question at Step 5B. It was traced and closed on 2026-12-05.

**What the files are, exactly.** `benchmarks/gpu_reference/greedy/control_expr.npy` and
`sampled/control_expr.npy` are byte-identical to each other and to
`cells[0]["expression"]` of the `k562` entry of `controls_sample.json` in the
`google/cellgemma-e4b` repository, read as float32 — one cell, `cell_id`
`GGGACCTGTCATGGCC-1`, 18,238 values, already pseudobulked, library-size normalised and
log1p transformed by Google. `genes.npy` is that file's gene axis in upstream order.
`k562_baseline.npy` is `max(0, control + mean_delta_global)` computed from that array and
from `decoders/k562/mean_delta_global.json` in the same repository. All three reproduce
exactly from upstream; `scripts/verify_reference_provenance.py` downloads the upstream
file and checks it.

**Layer 1 — the distribution we actually copied from.** The CellGemma repository declares
`license: apache-2.0` with `license_link: https://ai.google.dev/gemma/apache_2`, which
resolves to the unmodified Apache License 2.0. The declaration is repository-wide: there
is no `LICENSE` or `NOTICE` file in the repository, no per-file carve-out, and
`controls_sample.json` is one of its files (revision
`6212145e0131d3744171739ea5232afc6aaa7c76`, read 2026-12-05). Apache-2.0 §4 grants
permission to "reproduce and distribute copies of the Work or Derivative Works thereof in
any medium", subject to carrying the licence and the attribution notices. **So the
upstream permission does explicitly cover redistribution**, which is what Step 5B could
not establish. What it does not do is warrant Google's own title: §7 and §8 disclaim
warranties, including of title and non-infringement, so the grant is only as good as
Google's rights. That is the same footing on which the weights, the decoders and the
notebook are used.

**Layer 2 — the underlying measurement.** The model card names "Nadig & Replogle
Perturb-seq" as the source of its K562 CRISPRi data. The K562 genome-scale screen is
Replogle et al., *Cell* 2022; its **processed Perturb-seq datasets are published under
CC BY 4.0** (<https://doi.org/10.25452/figshare.plus.20029387>, licence read from the
figshare API on 2026-12-05), and the raw reads are in NCBI SRA under BioProject
PRJNA831566. CC BY 4.0 permits redistribution and adaptation with attribution. Google
does not say which deposit each control cell came from, so this is the most likely origin
rather than a documented one; the attribution in `NOTICE` names it as such.

**Layer 3 — proportionality.** What is committed is one cell out of roughly two million
in that screen, already transformed, with no perturbation and no sequencing data. Under
US law the measurements themselves are facts rather than expression; under the EU
database right, a single cell is not a substantial part of the database.

**Verdict: redistribution is permitted, with attribution.** Two independent permissive
grants cover it — Apache-2.0 from the distributor we copied from, and CC BY 4.0 on the
most likely origin dataset — and the extract is de minimis in any case. The requirement
both licences impose is attribution, which is now in `NOTICE` and in the notebook.

**Residual risk, stated rather than hidden.** Google's Apache-2.0 grant cannot convey
rights Google does not hold, and the chain from `controls_sample.json` back to a specific
deposit is inferred from the model card, not documented by Google. If that inference is
ever shown to be wrong, the fallback is unchanged and cheap: delete the three arrays and
re-derive them at run time from the upstream file, whose sha256 checksums are already
recorded in every report's provenance block. `scripts/verify_reference_provenance.py`
exists so that this fallback is one script away rather than a rewrite.

**No change was made to the reference bytes.** The arrays are unchanged; what changed is
that their provenance is now documented, attributed and verifiable.

### Gene list (`genes.npy`)

18,238 HGNC gene symbols in the dataset's own order. The symbols themselves are facts
and not protectable individually; the ordered list is a thin extract of a third-party
file. **Assessment: low risk**, and it is replaceable by regenerating the order from the
same public source if ever challenged.

### Notebook

`notebooks/01_cellgemma_inference.ipynb` is a modified copy of
`docs/notebooks/cellgemma-inference.ipynb` from <https://github.com/google-gemma/docs> at
revision `13cc94d8f2be` (2026-12-01), published at
<https://gemma.ai/models/cellgemma/inference/>, Copyright 2026 Google LLC, Apache-2.0.
The upstream copyright and licence cells are kept unchanged. A cell-by-cell comparison
against that revision (2026-12-05) shows exactly two differences: `do_sample=True` becomes
`do_sample=False` in the generation cell, and three cells are appended (two inspection
cells and `save_reference`, which writes the committed GPU reference files). Both the
attribution and this list of modifications are now in the notebook's third cell, and the
same attribution is in `NOTICE`. **Status: resolved.**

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
| Notebook adapted from Google's | Resolved — attribution and modification list in the notebook and `NOTICE` |
| `control_expr.npy`, `k562_baseline.npy`, `genes.npy` | Resolved — Apache-2.0 upstream, CC BY 4.0 at origin, attributed in `NOTICE` |

**No item is unresolved as of 2026-12-05.** The attribution that both licences require is
in `NOTICE`; `scripts/verify_reference_provenance.py` re-checks that the committed arrays
still match upstream.

## Git history

The history was reviewed for material removed from the current tree (2026-12-05, and
re-run after the Step 5C commit):

- Exactly one commit has ever deleted a file: the Step 5C commit `2e2f34a`, which removed
  five of this project's own screenshots (`docs/screenshots/example_*.png`,
  `live_no_key.png`) when the final captures replaced them. They are screenshots of this
  app taken by us; they remain reachable in history and carry the same status as what
  they show, which is now cleared. Nothing third-party has ever been deleted.
- No credential patterns appear in any commit's content (`git log -p --all` scanned for
  API-key, Hugging Face token, OpenAI-style key and private-key headers; the only match
  is the regex inside the test that checks for them).
- `.env` has never been tracked; only `.env.example`, which has an empty key field.
- The committed example report has carried **zero** non-empty abstracts in every commit
  it has existed in, not just the current one.
- The largest blob ever committed is `genes.npy` (1.0 MB); no model weights, index or
  dataset has ever been added and later removed.
- Notebook outputs contain no key-like strings and no embedded images.

### Artifacts derived from the control cell

Because the status of the control cell carries to anything computed from it, the
dependency was mapped rather than assumed (2026-12-05):

| Artifact | How much of the control cell it carries |
|---|---|
| `greedy/`, `sampled/predicted_expr.npy` | 18,213 of 18,238 values are exactly `k562_baseline`; only the 25 predicted genes differ |
| `greedy/`, `sampled/predicted_lfc.npy` | the same 18,213 values equal `baseline - control`, i.e. the model's own mean shift |
| `k562_baseline.npy` | `max(0, control + mean_delta_global)`; the control is recoverable wherever the result is positive (14,855 of 18,238 genes) |
| `app/examples/*.json`, `docs/examples/*.md`, the app and its screenshots | only the 25 genes a report discusses |

All of these inherit the Apache-2.0 / CC BY 4.0 position above, and all are listed in
`NOTICE`.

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
