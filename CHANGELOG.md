# Changelog

Notable changes to PerturbEvidence (formerly BioResearch Copilot). The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); this project uses
[semantic versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.4] — 2026-12-15

**Full-length generation research and documentation corrections.** The application,
prompt (`research-report-v2`), retrieval, ranking, validation logic, models and the
original 25-gene reference prediction are unchanged. The app still interprets that
precomputed prediction; it does not run, import or interpret new CellGemma predictions.
No new application features.

### Added

- **Experimental full-length generation (Phase 3), as research records.** On local
  hardware (Apple M4 Pro, bf16, no quantization), the pinned CellGemma revision and the
  reference prompt produced a greedy prediction that stopped on its own at `<eos>` after
  1,026 tokens: 512 valid signed gene entries naming 507 distinct genes, with five
  repeats and one dangling sign. This is one prediction for one model, cell, perturbation
  and configuration; natural termination is not evidence of biological completeness.
  Outputs, manifests and checksums are in `benchmarks/phase3/`; findings in
  `docs/phase3/findings.md`.
- **Decoder analysis on real prefixes,** kept per occurrence so repeated genes are never
  collapsed (`decoder_occurrences.csv`), with occurrence, first-occurrence and
  notebook-vector summaries. Decoded inside the full list, the first 25 entries agree in
  sign with their tokens 25/25 (0/25 when decoded alone), as do the 25 reference genes;
  cumulative agreement is 50/50, 123/128, 242/256 and 273/512, and 0 in the bottom quarter
  of each direction list.
- **Reproduction measures,** reported separately: the T4 reference and the MPS run share a
  5-entry common prefix, 12/25 positional agreement and 22/25 genes (Spearman 0.992), with
  different membership in both direction lists; same-machine runs are identical.
  Teacher-forcing shows near-tied steps at bf16 resolution; the cause of the cross-machine
  difference is not established.
- A synthetic factorial decoder probe separating list length, composition, rank and
  baseline (results apply to the tested grid only).
- Feasibility assessments for comparing predictions with measured K562 CRISPRi data
  (Replogle 2022, CC BY 4.0, a CellGemma training-data family, so any comparison would be a
  consistency check) and for later pathway analysis. Neither was implemented.
- `scripts/phase3_*.py`, a free-Colab notebook (`notebooks/03_phase3_generation.ipynb`)
  and offline tests for the recorded artifacts.

### Changed

- **Decoder explanation updated.** The v0.1.3 hypothesis (a truncated list) is now
  supported by a real full-length prediction for the top of the list. The decoder is
  still not validated: its signs collapse in the lower half of a full-length list, and no
  decoded value has been compared with measured expression. Updated in the app's caveat
  (shown in every new report), README, tutorial, limitations, decoder caveat, project
  page and article one (with a second dated correction; the original publication date and
  the 14 December correction are kept). Historical reports and earlier release notes keep
  their wording, with dated annotations where they are shown.
- The app's decoder help text no longer calls the disagreement a "suspected, unconfirmed
  decoder direction issue".

## [0.1.3] — 2026-12-15

**Scientific corrections.** A corrective release: the research pipeline, prompt, retrieval
method, validation logic, models and prediction files are unchanged. No new features.

### Changed

- **Decoder explanation revised.** All 25 decoded residuals still have the opposite sign
  to their tokens, but the likeliest explanation is no longer "a possible
  direction-encoding issue". The decoder's stored training-feature statistics (BatchNorm
  means) are about 1,000 `+` and 600 `−` genes per list. Raising both list-length features
  together (62% `+`) to synthetic totals of 200 or more makes the same 25 genes decode with
  their tokens' signs (25/25, both runs); agreement deteriorates toward the bottom of such
  long synthetic lists. The likeliest cause is decoding a truncated 25-gene list far
  shorter than those averages. Still unconfirmed and not resolved: no full-length
  prediction has been decoded. Updated in the app's caveat (shown in every new report),
  README, tutorial, limitations, decoder caveat, project page and article one (with a
  dated correction). Historical reports and release notes keep their original wording,
  with dated annotations where they are shown.
- **Limitations, made specific.** The 25-gene length of the prediction and what it
  implies; the strict `+`/`−` alternation of the output and the absence of magnitudes in
  the tokens; a decoder-free check of which tokens imply a direction versus the untreated
  control (23 of 25); index-mode retrieval ranking the whole on-disk index, including
  papers from earlier questions; and the evidence-labelling, transfer and wording failures
  seen in the two recorded reports. No quantitative evaluation exists yet, and the page
  says so. The project's own hosted test deployment is described as discontinued.
- **Automatic report limitation corrected:** evidence can include papers saved in an
  existing persistent index for earlier questions. Wording only; retrieval is unchanged.
- README tests badge replaced by a CI status badge (the count was stale).
- **`scripts/research_report.py --run-dir` fails closed.** It accepts only a run listed in
  the provenance manifest as allowed for reports, with the MYC/K562 context and unchanged
  run and shared files (`genes.npy`, `k562_baseline.npy`), and otherwise exits with an
  error before any search or model call, instead of labelling any folder MYC/K562. The
  greedy reference run (the default) is the only run allowed; the sampled run is
  comparison-only.

### Added

- `scripts/investigate_decoder.py`: a reproducible decoder investigation at the pinned
  revision, using cached decoder files only unless `--allow-download` is given, with results in
  `benchmarks/decoder_investigation/k562_myc_cell0.json` (`--check` recomputes them).
- `benchmarks/gpu_reference/provenance.json`: sidecar provenance for the committed runs
  (model and notebook revisions, decoder checksums, control cell ID, what `run_info.json`
  does and does not record, checksums of every file). The run files are unchanged.
- Pinned CellGemma revision (`6212145e…`) and k562 decoder checksums in code; both decoder
  scripts download only that revision.
- **Articles on the project page.** An Articles section (`articles/`) with article one,
  *Beyond CellGemma: Literature-Grounded Interpretation of Single-Cell Perturbation
  Predictions with PerturbEvidence*, by Daniel Hernandez: a technical research write-up, not
  a peer-reviewed publication. The page is rendered at build time from
  `docs/articles/01-beyond-cellgemma.md`, the only copy of the article, by
  `site/articles.py` (standard library; no scripts, analytics or cookies). It has a byline,
  reading time, section navigation, numbered references, figures and social-sharing
  metadata.
- Article one, editorial pass before publication: prompt v1 of the historical example
  (which included the experimental decoded values) is distinguished from current prompt
  v2; gene validation is described as covering signed gene references only; schema and
  contrary-probe claims are no longer absolute; Gemini eligibility and terms are stated;
  numbered citations added.

## [0.1.2] — 2026-12-13

**Rebrand: BioResearch Copilot is now PerturbEvidence** — *From perturbation predictions to
scientific evidence.* A naming and presentation release: the research pipeline, models,
retrieval method, validation logic, prediction files and recorded results are unchanged.

### Changed

- Name, wordmark (a white ring around a white dot, in the same deep blue), tagline, banner
  and favicon, in the app, README, current documentation, project page and article drafts.
  A temporary "formerly BioResearch Copilot" notice (v0.1.0 was an internal version; v0.1.1
  was the first publicly tagged release) appears in the app
  header, README and project page.
- **Corrected wording.** The app no longer says "Every claim points to a retrieved paper",
  and the banner no longer says "Every claim is cited" or "Every quotation verified". The
  app, README, banner and citation abstract now state what validation checks — citations
  against the retrieved papers, quotations word for word against their abstracts, gene
  names and directions against the prediction — and that the report's prose and
  scientific interpretations are not independently verified.
- Python distribution renamed `bioresearch-copilot` → `perturbevidence` (version 0.1.2).
  Imports are unchanged (`src`). Europe PMC requests identify as `perturbevidence/0.1`.
- `CITATION.cff`: the new title; v0.1.1 is listed under `references` with its original name
  and release date, so it stays citable as released.
- Terms of use for hosted deployments: the new name only; version `2026-12-12.1`, so a
  hosted session asks for acceptance again.
- Screenshots and the demonstration recording were re-captured from the offline historical
  example (no Gemini request). Historical screenshots of earlier steps are unchanged.
- Measured results: "no confirmed out-of-memory restart" (README, project page, article).

- **Repository renamed** from `bioresearch-copilot` to `perturbevidence`: it is now
  `github.com/Danny4277/perturbevidence`, and `git clone` creates a `perturbevidence/`
  folder. GitHub redirects the old repository address; existing clones should run
  `git remote set-url origin https://github.com/Danny4277/perturbevidence.git`.
- **Project page moved** to `danny4277.github.io/perturbevidence/`. The old address
  `danny4277.github.io/bioresearch-copilot/` no longer works and is not redirected.

### Kept for compatibility

- All `BIOCOPILOT_*` environment variables and secrets, including both generation kill
  switches, and the `biocopilot.metrics` log name. They are documented as legacy names in
  `docs/install.md`; there are no `PERTURBEVIDENCE_*` equivalents.
- The v0.1.1 tag, release and archives; historical reports, step reports and measurements.

## [0.1.1] — 2026-12-13

The first public, tagged release: an early-access research preview distributed as fully
functional, local-first research software. Researchers install it on macOS, Linux or
Windows and generate live reports with their own Gemini API key; the historical example
works offline with no key. There is no public hosted deployment; a private deployment is
kept for demonstrations.

### Local installs

- Runtime literature retrieval for local installs, reusing the hosted per-report Europe PMC
  search and in-memory EmbeddingGemma index (same four queries, bounds, timeouts and
  retrieval record). `BIOCOPILOT_RETRIEVAL` = `runtime`, `index` or `auto` (default: an
  existing or named index is kept, otherwise runtime), in the app and
  `scripts/research_report.py --retrieval`. A new install needs no index; indexed
  retrieval is unchanged for those who build one. Retrieval only: no hosted terms step,
  wording or report cache locally.
- `scripts/doctor.py`: offline checks of Python, platform, packages, the committed
  prediction files, memory, disk, retrieval mode and credential presence, and optional
  `--network` checks of Europe PMC and Hugging Face model access (a metadata request). It
  never sends a Gemini request, never downloads the model and never prints a credential.
- `docs/install.md`: Python 3.12, per-platform steps for macOS (Apple silicon), Linux
  x86-64 (CPU-only PyTorch) and Windows, measured install sizes and memory, which
  dependency file is for what, and how to give the app a key. `.env.example` now says
  that nothing loads `.env`; `.streamlit/local-secrets.toml.example` is the local template
  (the existing one is for hosted deployments). `requirements.txt` is labelled as the
  notebooks' list.
- CI: a `local-install` job installs as the guide says on clean Ubuntu and Windows runners
  and runs the suite, the offline check and the doctor (no secrets, no model download).
- Windows fixes found by the new CI job: the app failed to start (its process metrics
  used the Unix-only `resource` module; Windows now uses `time.process_time` and the
  process memory counters); reports, indexes and the manifest are read and written as
  UTF-8 (the Windows default encoding could not write the report's minus signs);
  provenance and reference-manifest paths use forward slashes on every platform; a
  `.gitattributes` keeps LF line endings on checkout so the prediction files' recorded
  checksums hold on Windows (no stored file changed); the command-line scripts replace,
  rather than crash on, characters a legacy console cannot print. The tests' network
  guard now allows loopback, which asyncio uses internally on Windows.
- Hosted shared-key caps no longer apply to local installs: the daily request budget and
  the three-report session allowance are enforced only on hosted deployments. Locally the
  key is the researcher's own; the switches, concurrency slot, timeouts, bounded retries,
  provider quota handling and key-source provenance are unchanged. Local live mode names
  the key's source and says that requests may incur charges depending on the researcher's
  own provider account (`tests/test_local_limits.py`, 18 tests).
- Tests: `tests/test_local_runtime.py` and `tests/test_doctor.py` (52 tests).

### Compliance

- `TERMS_OF_USE.md` for hosted deployments: professional or academic research by adults
  aged 18 or over; no clinical use or medical advice; no personal, patient, confidential,
  unpublished or other sensitive input; the Gemini API's unpaid-service data use and its
  regional restriction; the Gemma use restrictions as a provision governing use, with the
  Gemma Terms of Use and Prohibited Use Policy linked; the status of literature content.
- On a hosted deployment, public or private, a browser session must tick an acceptance box
  before its first live report; the check is made on the server before any cache lookup,
  limit, slot or request, and a new terms version asks again. Local installs are not gated.
  The terms are readable on every page, and the About text states the audience.
- An example-only hosted configuration: both generation switches on and no Gemini or
  Hugging Face credentials, so a deployment serves the historical example and makes no
  request. It is tested but not deployed publicly: the release is local-first. The
  shared-key and personal-key implementations are unchanged for private and local use.
- `tests/test_terms.py`: the terms document, the acceptance gate in both live modes and for
  cached reports, session and version behaviour, the ungated local install, and the public
  example-only configuration (no request, no budget use, no model load).

### Documentation

- v0.1.1 pre-release review, draft release notes and deployment runbook (public
  configuration, moving the deployment to `main`, rollback) in `docs/release/`. README,
  limitations, licensing and data-privacy updated for the hosted app: early-access status,
  external service dependencies, deployment limitations, the Gemini API regional
  restriction on free-tier clients, and Gemma's Hosted Service terms. Secrets template:
  recommended public budget of 10; the diagnostics flag marked testing-only.
- Local-first release documentation: README rewritten for researchers installing the app
  with their own credentials, with live Gemini results and mocked-provider results
  labelled apart; `docs/tutorial.md` (historical example, offline check, dry run without
  Gemini, first live report, reading a report critically) and `docs/troubleshooting.md`
  (every app notice and setup failure); `CITATION.cff` (author provisional);
  `SECURITY.md` (private reporting, credential handling); `CONTRIBUTING.md` updated
  (Python 3.12, doctor, no live requests in tests, secrets.toml, licence of contributions);
  issue templates for bug reports, scientific issues and feature requests.
- Release notes and runbook revised for the local-first release: no public hosted app;
  the private deployment kept for demonstrations; protecting it before the repository is
  made public; tagging and rollback.
- Licensing review completed: the Google APIs Terms of Service (no credentials in open
  source, no exemption for local use, non-endorsement), local exports and the tutorial's
  excerpts, and the dependency licences re-read from a clean install (all permissive).
  `NOTICE` states non-affiliation. Data-privacy and hosting documents updated for local
  installs.

- Final release verification: `docs/release/v0.1.1-release-checklist.md` (verification
  results, licensing and redistribution, credential and personal-data scan, blockers,
  merge recommendation, public repository settings), a runbook procedure that removes the
  hosted credentials before the repository becomes public, exact tagging steps, and
  outlines for a project page and two articles. Terms of use §4 updated for the local-first
  release (terms version `2026-12-11.2`, so hosted sessions accept again).
- Consistency fixes: the macOS example-only environment is 0.44 GB in decimal units (it was
  given in GiB); a dead Europe PMC REST link replaced; `research_report.py --index` help
  names `BIOCOPILOT_INDEX`; the announcement draft mentions bringing your own key.

### Fixed

- Enabled primary buttons (*Generate report*) had white text on the white accent; their
  label is now deep blue.

### Added

- v0.1.1 Step 6 (private deployment testing): real pipeline progress events in the
  status box; `biocopilot.metrics` log lines and an opt-in diagnostics panel with stage
  times, CPU use, process memory and the container's limits. Fixes from the first cloud
  runs: Europe PMC requests time out after 30 s with one retry, within 150 s of search
  time per report; each report records `literature_coverage` (complete, incomplete, not
  searched) and the queries that failed, warns in the app and both exports when coverage
  is incomplete, and is then never cached (cache version 2); every Gemini request times
  out after 300 s, client-side timeouts are not retried, and one report's Gemini requests
  share a 420 s deadline. The landing page no longer promises 1–2 minutes.

- v0.1.1 Step 5: hosting preparation for Streamlit Community Cloud — `app/requirements.txt`
  (Python 3.12, pinned, CPU-only PyTorch through `--find-links`), a placeholder-only
  `.streamlit/secrets.toml.example`, secrets read from the environment or `st.secrets`,
  and a hosted mode that builds a per-report in-memory index from a bounded Europe PMC
  search (25 papers and 2 pages per query), forces search on and index
  saving off on the server, and loads EmbeddingGemma (batch 8) only on the first live
  report. Clear messages for missing secrets and model-access, network and memory
  failures. Measured in a clean Debian 11, 2-CPU, 2.7 GB container: about 1.7 GB peak and
  2.5–3 minutes of CPU embedding per fresh report. `scripts/measure_hosting.py`,
  `scripts/check_hosting_bundle.sh` and a `hosting-bundle` CI job. Not deployed. See
  [`docs/hosting.md`](docs/hosting.md).

- v0.1.1 Step 4: hosting limits — one generation at a time across both key types, a
  shared-key daily request budget that counts retries with atomic reservations, a
  process-wide shared-key pause after established daily exhaustion, three fresh shared
  reports per session, 2,000-character questions, bounded output tokens with truncated
  output never accepted, separate administrator switches for shared-key and for all fresh
  generation — and a bounded 24-hour cache of complete shared-key reports that passed
  validation without repair, for the suggested questions only, immutable, labelled in the
  app and both exports, and skippable for a fresh report. The daily budget of 100 is
  provisional until the project's free-tier quota is verified. In-memory counters reset on restart; the safeguard is a free-tier project with
  no billing. See [`docs/step4-limits-and-cache.md`](docs/step4-limits-and-cache.md).
- v0.1.1 Step 3: personal API keys — a masked field with Google AI Studio instructions and
  a disclosure (server-side transmission, Google's data-use terms, the visitor's own
  billing), the key held for that browser session only, a provider built per request with
  an explicit `api_key`, *Remove key*, separate quota state per key, and no fallback to the
  shared key. See [`docs/step3-personal-keys.md`](docs/step3-personal-keys.md).
- v0.1.1 Step 2: four access modes — historical example, live report, personal API key
  (shown as coming soon, with no key field) and install locally — and a failure panel
  that distinguishes established daily exhaustion, temporary rate limits, unidentified
  quota errors and rejected keys, with links to Google AI Studio and the GitHub
  quickstart. After established daily exhaustion, Generate is paused in that browser
  session for the affected quota scope only, until the midnight-Pacific reset. See
  [`docs/step2-access-modes.md`](docs/step2-access-modes.md).
- v0.1.1 Step 1: Gemini errors classified from the google.rpc envelope, one bounded
  retry policy, allowlisted error messages. See
  [`docs/step1-quota-classifier.md`](docs/step1-quota-classifier.md).
- Documentation and reproducibility for the first release: this changelog,
  [`CONTRIBUTING.md`](CONTRIBUTING.md), [`docs/architecture.md`](docs/architecture.md)
  with Mermaid sources and rendered SVG diagrams, consolidated
  [`docs/limitations.md`](docs/limitations.md),
  [`docs/reproducibility.md`](docs/reproducibility.md),
  [`docs/licensing.md`](docs/licensing.md) and
  [`docs/release-checklist.md`](docs/release-checklist.md).
- `scripts/verify_offline.py`: checks a clean clone with no API key, index, model
  download or network — prediction checksums, the historical example, a full mock-LLM
  pipeline run and the app in example mode.
- `requirements-lock-arm64.txt`: a platform-specific (macOS arm64) pin of the
  environment v0.1.0 was developed and demonstrated in. `pyproject.toml` remains the
  portable path.
- [`docs/data-privacy.md`](docs/data-privacy.md): what a live report sends to Gemini and
  Europe PMC, what not to submit, and Google's data-use terms for free and paid keys.
- A file-by-file redistribution inventory and a git-history review in
  [`docs/licensing.md`](docs/licensing.md), including two committed arrays whose
  redistribution rights were traced: `NOTICE` carries the required attributions, and
  `scripts/verify_reference_provenance.py` re-checks the committed arrays against
  upstream.
- Release materials for v0.1.0 in [`docs/release/`](docs/release/): draft release notes,
  a draft announcement, and a completed run of the release checklist recording what was
  verified.
- A final screenshot set at a consistent 1440 x 1620 in
  [`docs/screenshots/`](docs/screenshots/), an 89-second screen recording with its
  narration script in [`docs/media/`](docs/media/), a condensed README demonstration GIF,
  a deep-blue banner, and `scripts/record_demo.mjs`, which reproduces the recording.
- An explicit account of what is and is not reproducible in
  [`docs/reproducibility.md`](docs/reproducibility.md): the stored prompt-v1 example is
  fixed, live prompt-v2 reports are not.

## [0.1.0] — never tagged

Superseded by 0.1.1, the first tagged release; recorded here as history.

The first end-to-end version: a precomputed CellGemma prediction, read against the
published literature, presented in an app.

### Added

- **Step 1 — prediction.** CellGemma (`google/cellgemma-e4b`) GPU reference outputs for
  MYC CRISPRi knockdown in K562 control cell 0 (Colab, Tesla T4, sampled and greedy),
  committed under `benchmarks/gpu_reference/`. TPU smoke test on Cloud TPU v6e-1, plus
  GPU-vs-TPU comparison metrics and CI (ruff, pytest).
- **Step 2 — retrieval.** Europe PMC REST search with paging and retry, an
  EmbeddingGemma (`google/embeddinggemma-300m`) embedder with an offline hashing
  fallback, a flat vector store with cosine ranking, and citation formatting.
- **Step 3 — research pipeline.** Gemini through the `google-genai` SDK (default
  `gemini-3.8-flash`, provider and model configurable), Pydantic schemas for every
  stored field, direction-neutral retrieval with contrary probes, and validation that
  strips unknown citations, drops excerpts that are not verbatim in their abstract and
  checks gene identity and direction. First live run recorded in
  [`docs/step3-live-demo.md`](docs/step3-live-demo.md).
- **Step 4 — interface.** A Streamlit app with an offline historical-example mode and a
  live Gemini mode; Report, Publications, Prediction and Provenance tabs; JSON and
  Markdown downloads; one Gemini request per report, reused across tab switches and
  downloads. Live run recorded in [`docs/step4-live-demo.md`](docs/step4-live-demo.md).
- **Step 5A — product.** Product introduction, mode onboarding, a "How it works"
  section, suggested questions that never call Gemini, per-tab descriptions, inline
  explanations of residuals, LFC, evidence strength and citation validation, an About
  section, and a deep-blue visual identity with bold white accents whose chart steps are
  validated for that surface.

### Changed

- Prompt `research-report-v1` → `research-report-v2`: decoded LFC values are no longer
  given to the model, and the residual semantics of token signs are stated explicitly.
  The Step 3 report is preserved as recorded and annotated rather than regenerated.
- The primary prediction displayed is the ranked signed gene tokens; decoded expression
  values moved to a separate experimental section.

### Known issues

- **Decoder direction (unconfirmed).** Every decoded residual has the opposite sign to
  its CellGemma token; see [`docs/decoder-direction-caveat.md`](docs/decoder-direction-caveat.md).
  Not fixed, not worked around, and deliberately not "corrected" in the committed files.
- **Evidence labels are unverified** model judgment and skew generous. Stricter
  classification is planned as prompt v3.
- **No live CellGemma inference.** Every report interprets the same committed
  prediction. TPU verification (Step 1.4) is blocked on v6e capacity.

The full list is in [`docs/limitations.md`](docs/limitations.md).
