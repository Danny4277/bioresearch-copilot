# Release checklist

Run through this before tagging a version. Nothing here is automated away: the point is
that a person confirms each line.

The completed run for v0.1.0, with what each line actually returned, is
[`release/v0.1.0-checklist.md`](release/v0.1.0-checklist.md).

## 1. Code and tests

- [ ] `ruff check . && ruff format --check .` clean.
- [ ] `pytest` green locally and in CI on `main`.
- [ ] `python scripts/verify_offline.py` passes **in a fresh clone and a fresh virtual
      environment**, with no API key, no index, no model download and no network beyond
      installing dependencies.
- [ ] The app starts and example mode renders with no key:
      `streamlit run app/streamlit_app.py`.

## 2. Scientific integrity

- [ ] `benchmarks/gpu_reference/` is unchanged, and a loaded report shows
      `modified_since_commit: False`.
- [ ] The decoder caveat still matches reality: `python scripts/check_decoder_signs.py`
      still reports 25/25 residual disagreement and 14/25 LFC disagreement, and the app
      shows the same numbers.
- [ ] `PROMPT_VERSION` matches what the documentation claims, and any prompt change in
      this release bumped it.
- [ ] [`docs/limitations.md`](limitations.md) matches what the app and a freshly
      exported report say.
- [ ] No claim anywhere implies live CellGemma inference, clinical use, or that a
      verified excerpt proves support.

## 3. Secrets and content

- [ ] No credentials anywhere in the tree: `git grep -nE "AIza[0-9A-Za-z_-]{20,}|hf_[A-Za-z0-9]{20,}"`
      returns nothing, and `.env` is absent and git-ignored.
- [ ] A freshly exported JSON and Markdown report contain no key material.
- [ ] The committed example (`app/examples/*.json`) has no abstracts — the test
      `test_example_is_historical_and_has_no_restricted_content` covers this; confirm it ran.
- [ ] No literature index, model weights or large data files are committed
      (`git ls-files | xargs du -h | sort -h | tail`).
- [ ] Screenshots and the demo video show no API key, no personal data and no private
      paths.
- [ ] [`data-privacy.md`](data-privacy.md) still matches Google's current Gemini API
      terms and the abuse-monitoring page; update the quoted effective date.

## 4. Licensing

- [ ] [`docs/licensing.md`](licensing.md) re-checked against the model cards and Europe
      PMC pages it cites; update the review date.
- [ ] `LICENSE` present, and `pyproject.toml` still declares Apache-2.0.
- [ ] Third-party notices in the app's About section are accurate.
- [ ] The asset inventory in [`licensing.md`](licensing.md#asset-inventory-what-is-committed-and-under-what)
      has no item still marked **unresolved**. As of 2026-12-05 none is: the control-cell
      arrays were traced to `controls_sample.json` in the Apache-2.0 CellGemma repository
      and to CC BY 4.0 Perturb-seq data, and both licences' attribution requirement is met
      by `NOTICE`. Re-run `python scripts/verify_reference_provenance.py` (needs network).
- [ ] `notebooks/01_cellgemma_inference.ipynb` carries attribution to Google's upstream
      notebook, names its revision, states its licence and lists this copy's
      modifications; the upstream copyright and licence cells are unchanged.
- [ ] `NOTICE` is present, is shipped with the source, and its attributions still match
      the asset inventory.
- [ ] Git history re-checked for credentials and removed third-party assets
      (`git log -p --all`, `git log --diff-filter=D --name-only --all`).

## 5. Documentation

- [ ] README quickstart followed verbatim on a clean machine.
- [ ] `CHANGELOG.md` has an entry for this version, with its known issues.
- [ ] Architecture diagrams regenerated if the pipeline changed, and the SVGs match
      their `.mmd` sources.
- [ ] Every internal link resolves; screenshots match the current interface.

## 6. Release

- [ ] Version in `pyproject.toml` matches the tag.
- [ ] Repository visibility decided deliberately, with the owner's explicit approval.
- [ ] Tag and GitHub release created **only after** the owner approves the final
      materials.
- [ ] Release notes state the known issues and that live CellGemma inference is not
      included.
