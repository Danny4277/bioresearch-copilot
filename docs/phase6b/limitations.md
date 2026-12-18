# Phase 6B — what this does not establish

## Scientific

* **No new prediction exists.** The only genuine prediction in the repository is still the
  one committed in v0.1.1: MYC CRISPRi knockdown, K562 control cell 0, one greedy CellGemma
  run. No inference was run in this phase. Every other artifact referred to anywhere in this
  branch is a synthetic fixture with invented numbers, built by `scripts/phase6a_fixtures.py`
  and labelled as such wherever it can be seen.
* **Nothing here says the generalized retrieval retrieves better.** The retrieval work was
  evaluated against synthetic abstracts and mocked providers. That shows the queries are
  built from the selected artifact's own perturbation type, target and cell line, and that a
  chemical perturbation is never described as a knockdown. It does not show that the papers
  found for a chemical perturbation are the right papers; no proxy-graded benchmark was run
  and no human judged a single retrieved abstract.
* **Nothing here says the context-aware prompt reasons better.** `research-report-v2-context`
  is an unvalidated candidate, used only for imported artifacts. It has never been compared
  against `research-report-v2` on report quality by any grader, human or model.
  `research-report-v2` remains the production prompt with its hash frozen, and
  `research-report-v3-experimental` remains a separate unvalidated candidate.
* **The decoder caveat is unchanged.** For the reference prediction, decoded magnitudes are
  still experimental, the sign disagreement documented in `docs/decoder-direction-caveat.md`
  is still unresolved, and decoded values are still kept out of the prompt.
* **An imported artifact's direction semantics are only as good as its manifest.** Where a
  manifest states no direction reference, the prompt is told the signs order the genes and
  must not be described as up- or downregulation. Where a manifest does state one, the report
  interprets the signs as that reference describes them; nothing verifies that the manifest
  is telling the truth. An artifact's metadata is treated as untrusted for safety (paths,
  checksums, dtypes, sizes) but is taken at its word scientifically.
* **Missing is not zero.** Absent dose, exposure, organism or dataset stays "not recorded"
  through the context, the prompt and the report. The report therefore says less about such
  an artifact than about the reference prediction, which is correct and not a defect.

## Operational

* **The hosted application is unchanged.** It has no registry, so it has no selector and
  serves only its approved reference prediction. The registry is a local, explicitly
  configured path (`BIOCOPILOT_REGISTRY`); synthetic fixtures are listed only under the
  additional `BIOCOPILOT_ALLOW_SYNTHETIC_PREDICTIONS=1` engineering-test flag, which the
  hosted path cannot reach.
* **There is no upload path, by design.** Artifacts are registered from a local folder by
  someone who already has shell access to the machine. Nothing in this branch accepts a file
  from a browser.
* **The shared cache starts empty.** See `cache-migration.md`.
* **Synthetic fixtures cannot produce a report at all.** The execution path refuses a
  synthetic selection against anything that reaches outside — a non-mock provider, a real
  embedder, or literature fetching — so in the application, where the provider is Gemini
  and fetching is on, a fixture can be inspected but never reported on. That is deliberate:
  a report about invented numbers would cost a real request and read like a finding. The
  consequence is that the imported-artifact *reporting* path is exercised by tests and by
  the CLI with mocked providers, not by clicking through the app with a fixture.
* **Registration is validated at selection, not continuously.** An artifact is
  fully loaded and checksummed before it enters the index, and re-verified on every
  selection, so a later modification fails closed rather than being served. But an artifact
  that was valid and is now gone, moved or changed simply becomes unavailable; the registry
  does not repair or re-locate it. Re-verification happens on every run of the page rather
  than once per session, so an artifact edited underneath a live session fails on its next
  interaction — but an interaction is needed; a session sitting idle on a page is not
  watching the file.
* **Multi-prediction behaviour outside the app and CLI is untested.** Scripts other than
  `scripts/research_report.py` still load the reference prediction directly. That is
  deliberate — the benchmark and evaluation scripts are pinned to the reference run — but it
  means a second prediction cannot currently be benchmarked.
* **Only the integration was demonstrated end to end.** `tests/test_phase6b_integration.py`
  drives the real pipeline with a mock provider and a store of two synthetic abstracts. It
  demonstrates routing, isolation, refusal and labelling. It is not a test of report quality.
