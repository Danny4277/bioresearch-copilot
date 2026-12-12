# Contributing

Thanks for looking at BioResearch Copilot. It is a research prototype, so the bar that
matters most is not style: it is that nothing in the interface or a report overstates
what the evidence shows.

## Ways to contribute

- **Report a bug** with the *Bug report* issue template. Include the output of
  `python scripts/doctor.py` (it contains no credentials) and, if a report is involved,
  its Provenance block.
- **Report a scientific problem** — a mislabelled piece of evidence, a misleading
  sentence in the interface, a caveat that is missing — with the *Scientific issue*
  template. These matter as much as code bugs.
- **Improve the documentation**: the [tutorial](docs/tutorial.md),
  [install guide](docs/install.md) and [troubleshooting](docs/troubleshooting.md) are
  meant for researchers new to the tool; unclear steps are bugs.
- **Propose a change** with the *Feature request* template before writing a large pull
  request. The project is deliberately narrow (one precomputed prediction, Europe PMC,
  validated reports); proposals that widen it need a discussion first.

**Never paste an API key or token into an issue or pull request.** Security problems go
through [SECURITY.md](SECURITY.md), not public issues.

## Getting set up

Python 3.12 is the tested version ([install guide](docs/install.md)).

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,app]"
python scripts/verify_offline.py    # no API key, index or network needed
pytest
```

For live reports add the `embeddings` and `llm` extras (and CPU PyTorch first on Linux),
then check with `python scripts/doctor.py --network`. You do not need a Gemini key to
contribute: every test uses mock providers.

## Before you open a pull request

```bash
ruff check . && ruff format --check . && pytest
```

CI (`.github/workflows/ci.yml`) runs exactly that on every pull request and push to
`main`, plus a clean install and the suite on Ubuntu and Windows, and it must pass. Work on
a branch; `main` is updated through pull requests. If you change file handling, keep it
portable: read and write text as UTF-8, and build paths that are recorded in reports with
forward slashes.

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

**Secrets.** Keys come from the environment, the git-ignored `.streamlit/secrets.toml`, or
the masked Personal API key field, and go to the Gemini client only. Never log, display,
cache, store or export a key, never put one in an error message, and never commit
`.streamlit/secrets.toml` or `.env`. Tests use fabricated keys. The committed example report
must carry no credentials and no abstracts — a test enforces the latter.

**No live requests in tests or CI.** Tests must not call Gemini, Europe PMC or Hugging Face:
use the mock providers, the offline Europe PMC stand-ins and the network guard in
`tests/netguard.py`.

## Code conventions

- Python 3.10+ (3.12 tested), ruff for linting and formatting, 100-character lines.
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

## Licence

By contributing you agree that your contribution is licensed under the project's
Apache-2.0 licence ([LICENSE](LICENSE)). Do not contribute material you do not have the
right to license, including abstracts or full text of papers, model weights, or data under
other terms.
