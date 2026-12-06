# Contributing

Thanks for looking at BioResearch Copilot. It is a research prototype, so the bar that
matters most is not style: it is that nothing in the interface or a report overstates
what the evidence shows.

## Getting set up

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,app]"
python scripts/verify_offline.py    # no API key, index or network needed
pytest
```

See [`docs/reproducibility.md`](docs/reproducibility.md) for the live-report extras, the
platform-specific lock and how to rebuild the literature index.

## Before you open a pull request

```bash
ruff check . && ruff format --check . && pytest
```

CI (`.github/workflows/ci.yml`) runs exactly that on every pull request and push to
`main`, and it must pass. Work on a branch; `main` is updated through pull requests.

## House rules

**Scientific honesty comes first.**

- Do not change the committed GPU reference outputs in `benchmarks/gpu_reference/`.
  Report provenance is anchored to those bytes and their checksums.
- Do not "fix" the decoder direction by flipping a flag. The disagreement is documented
  as suspected and unconfirmed in
  [`docs/decoder-direction-caveat.md`](docs/decoder-direction-caveat.md); if you
  establish the truth, change the documentation with the evidence.
- A prompt change needs a new `PROMPT_VERSION`. Reports record the version and a hash of
  the prompt, so an unversioned edit silently breaks that record.
- Never weaken validation to make a report look better. Unknown citations, unverifiable
  excerpts and mismatched genes must keep being removed and recorded.
- If you add a claim to the interface, make sure it is also true in an exported report.
  Product copy lives in `app/content.py`; scientific caveats come from the pipeline
  (`DECODER_CAVEAT`, `automatic_limitations`) so that the two cannot drift apart.

**Keep it offline-first.** Tests and `scripts/verify_offline.py` must pass with no API
key, no network, no literature index and no model download. Use `MockLLMProvider` and
`HashingEmbedder`.

**Secrets.** API keys are read from the environment by the SDK only. Never add a key
field to the interface, never log a key, never commit `.env`. The committed example
report must carry no credentials and no abstracts — a test enforces the latter.

## Code conventions

- Python 3.10+, ruff for linting and formatting, 100-character lines.
- `app/view_models.py` holds data preparation and imports no Streamlit, so it can be
  unit-tested; `app/views.py` renders. Keep that split.
- Pydantic models in `src/pipelines/schemas.py` are the contract for anything stored or
  exported; extend them rather than passing loose dictionaries.
- Give Streamlit widgets a `key`, and select them by key in tests: layout changes move
  indices.

## Tests

- Unit tests for view models and pure functions.
- `streamlit.testing.v1.AppTest` for interface behaviour, with an absolute path to
  `app/streamlit_app.py`.
- When you touch anything that affects reports, assert on the numbers that pin the
  science: the 25/25 and 14/25 sign checks, the prompt version, the validation counts.

## Reporting problems

Open an issue with what you expected, what happened, and the provenance block from the
report if one is involved — model versions, prompt version and the prediction commit are
all in the Provenance tab and in every export.
