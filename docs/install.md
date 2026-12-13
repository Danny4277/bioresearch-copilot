# Installing PerturbEvidence

PerturbEvidence runs on your own computer, with your own Gemini API key. There are
two levels of install:

- **Example only**: the historical example report, the tests and the offline check. No
  key, no account, no network after installing.
- **Live reports**: you ask a question, the app searches Europe PMC, ranks the papers
  with EmbeddingGemma on your computer and asks Gemini for a validated report. This
  needs a Gemini API key, a Hugging Face account that has accepted the EmbeddingGemma
  terms, and an internet connection.

`python scripts/doctor.py` checks your setup at any point and says what to fix.

## Supported platforms

| Platform | Status | How it was tested |
| --- | --- | --- |
| macOS on Apple silicon (arm64) | supported | clean install by hand, Python 3.12.8, macOS 15 |
| Linux x86-64 | supported | clean install in CI (GitHub-hosted Ubuntu runner), Python 3.12 |
| Windows x86-64 | supported | clean install in CI (GitHub-hosted Windows runner), Python 3.12 |
| macOS on Intel | example only | current PyTorch releases publish no Intel macOS builds |
| Linux arm64 | untested | |

**Python 3.12 is the recommended and tested version.** The package declares Python 3.10
or newer, and the suite also passes on 3.14 on macOS, but 3.12 is what the release is
tested on everywhere.

## Measured requirements

Measured on 2026-12-11. These are measurements of one run on each platform, not
guarantees: sizes change with dependency versions. Sizes are decimal gigabytes (10⁹ bytes)
of the files on disk.

| | Example only | Live reports |
| --- | --- | --- |
| Install time, macOS arm64 (no pip cache, fast connection) | 16 s | 55 s |
| Virtual environment, macOS arm64 | 0.44 GB | 1.5 GB |
| Virtual environment, Linux x86-64 (CPU PyTorch, Python 3.12.16) ¹ | — | 1.85 GB |
| Virtual environment, Windows x86-64 (Python 3.12.10) ¹ | — | 1.45 GB |
| EmbeddingGemma download (Hugging Face cache, once) | none | 1.26 GB |
| Repository clone (with history) | 22 MB | 22 MB |
| Peak memory of one report, command line, macOS arm64 | — | 1.07 GB |
| Peak memory of one report, Streamlit app, Linux container (2 CPUs) ² | — | 1.78 GB |

¹ Clean installs on GitHub-hosted runners (the `local-install` CI job, which prints the
size on every run); both installed `torch 2.15.0+cpu`. The full suite (473 tests), the
offline check and `scripts/doctor.py` passed on both.

² From deployment testing of the hosted app, which uses the same runtime retrieval and
embedding batch size (docs/step6-deployment-testing.md).

8 GB of memory is a comfortable minimum for live reports alongside a browser. A report
takes a few minutes, most of it spent waiting for Europe PMC and Gemini; the command-line
run above took 55 s without the Gemini step.

## 1. Get Python 3.12

- **macOS (Apple silicon):** the installer from python.org, or `brew install python@3.12`.
- **Linux:** your distribution's `python3.12` package (with `python3.12-venv` on Debian
  and Ubuntu), or the deadsnakes PPA, pyenv or uv.
- **Windows:** the installer from python.org; tick "Add python.exe to PATH". The `py`
  launcher then finds it as `py -3.12`.

## 2. Clone and create a virtual environment

macOS and Linux:

```bash
git clone https://github.com/Danny4277/perturbevidence
cd perturbevidence
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

Windows (PowerShell):

```powershell
git clone https://github.com/Danny4277/perturbevidence
cd perturbevidence
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

If PowerShell refuses to run the activation script, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or use `.venv\Scripts\activate.bat`
from Command Prompt.

## 3. Install

**Example only** (all platforms):

```bash
pip install -e ".[dev,app]"
python scripts/verify_offline.py
```

**Live reports.** On **Linux**, install the CPU build of PyTorch first. The default Linux
build bundles CUDA libraries (several GB) that this app does not use: everything runs on
the CPU.

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu   # Linux only
```

Then, on every platform:

```bash
pip install -e ".[dev,embeddings,llm,app]"
```

On macOS and Windows the standard PyTorch build is already CPU-only (on Apple silicon it
can also use the GPU through Metal).

### Which dependency file is which

| File | For | Use it? |
| --- | --- | --- |
| `pyproject.toml` | the package and its extras: `app`, `embeddings`, `llm`, `dev` | **yes**: `pip install -e ".[...]"` as above |
| `requirements.txt` | the TPU and Colab notebooks in `notebooks/` (unpinned; includes the single-cell stack) | not for the app |
| `app/requirements.txt` | Streamlit Community Cloud (pinned, Python 3.12, CPU PyTorch) | hosted deployments only |
| `requirements-lock-arm64.txt` | an exact snapshot of one macOS arm64 environment on Python 3.14 (docs/reproducibility.md) | only to reproduce that environment |

## 4. Credentials

### Hugging Face (live reports)

EmbeddingGemma (`google/embeddinggemma-300m`) is a gated model.

1. Sign in at huggingface.co and accept the terms on
   https://huggingface.co/google/embeddinggemma-300m.
2. Create a **read** token in your Hugging Face settings.
3. Run `hf auth login` and paste it when asked. (Or set `HF_TOKEN`, which takes
   precedence over the login.)

The model (1.26 GB) is downloaded the first time a live report runs, not at install.

### Gemini API key (live reports)

Create a key in Google AI Studio (https://aistudio.google.com/apikey). The key is yours,
used under your own agreement with Google: check that you are eligible to use the Gemini
API where you are and for your purpose. Using your own key does not by itself exempt you
from any of Google's terms; see docs/data-privacy.md for what the free tier means for
your data.

Give it to the app in **one** of three ways:

| Where | How | Seen by |
| --- | --- | --- |
| Your shell | macOS/Linux: `export GEMINI_API_KEY=...` · PowerShell: `$env:GEMINI_API_KEY = "..."` | the app and the command-line scripts started from that shell |
| `.streamlit/secrets.toml` | `cp .streamlit/local-secrets.toml.example .streamlit/secrets.toml`, then edit | the Streamlit app only |
| Personal API key mode | paste it into the app | that browser session only, for one report at a time |

**Nothing loads a `.env` file.** `.env.example` is a reference list of the settings, not
a file the app reads. Do not copy `.streamlit/secrets.toml.example`: it is the template
for hosted deployments and switches on hosted mode.

`.streamlit/secrets.toml` and `.env` are git-ignored. The app never displays a key and
never writes it into a report, a log or an export.

## 5. Check and run

```bash
python scripts/doctor.py              # offline checks
python scripts/doctor.py --network    # also Europe PMC and Hugging Face model access
streamlit run app/streamlit_app.py    # http://localhost:8501
```

`doctor.py` never sends a Gemini request (the key is checked for presence only, so no
quota is used), never downloads the model, and never prints a credential. `--network`
makes one small Europe PMC search and one Hugging Face metadata request.

## Literature retrieval

Live reports need papers. There are two ways to get them; the app and
`scripts/research_report.py` choose with `BIOCOPILOT_RETRIEVAL`:

| Value | What happens |
| --- | --- |
| `runtime` (**recommended**) | Each report runs its four Europe PMC searches (up to 25 papers each, two result pages, a 30 s timeout with one retry per request, 150 s of search time in all), ranks the papers with EmbeddingGemma in memory and discards them afterwards. No index to build or keep up to date. |
| `index` (advanced) | Each report uses a literature index on disk, built with `scripts/literature_index.py` (`data/index`, or `BIOCOPILOT_INDEX`). New papers can be searched for and optionally saved into it. |
| `auto` (default) | `index` if an index exists at `data/index` or `BIOCOPILOT_INDEX` is set, otherwise `runtime`. A new install therefore uses runtime retrieval, and an install that already built an index keeps using it. |

Both use the same four queries, the same EmbeddingGemma ranking, the same validation and
the same retrieval record in every report (which queries ran, how many papers each
returned, and any that failed or timed out). Runtime retrieval locally is retrieval only:
it does not switch on any of the hosted deployment's limits, terms step, shared-key
wording or report cache.

To build an index for the advanced workflow:

```bash
python scripts/literature_index.py build "MYC AND K562" --max-results 100
```

## Command line

```bash
python scripts/research_report.py                    # default MYC/K562 question
python scripts/research_report.py "Is MYC required for ribosome biogenesis in K562?"
python scripts/research_report.py --provider mock    # dry run: real retrieval, no Gemini request
python scripts/research_report.py --retrieval index  # use the index on disk
```

Reports are written to `data/reports/` (git-ignored) as Markdown and JSON.

## Legacy configuration names

PerturbEvidence was called BioResearch Copilot up to v0.1.1: v0.1.0 was an internal version
and v0.1.1 was the first publicly tagged release. To keep existing
installs, scripts and deployments working, these names are **unchanged** and are the only
ones the software reads:

| Legacy name | What it is |
| --- | --- |
| `BIOCOPILOT_*` environment variables and Streamlit secrets | every setting, for example `BIOCOPILOT_RETRIEVAL`, `BIOCOPILOT_INDEX`, `BIOCOPILOT_LLM_MODEL` and, on hosted deployments, the generation kill switches `BIOCOPILOT_DISABLE_ALL_GENERATION` and `BIOCOPILOT_DISABLE_SHARED_GENERATION`. The full list is in [`.env.example`](../.env.example) and [`hosting.md`](hosting.md) |
| `biocopilot.metrics` | the logger name of the app's stage and memory lines |
| `from src…` | Python imports; the package has never carried the product name |

There are no `PERTURBEVIDENCE_*` equivalents: setting one does nothing.

**The repository was renamed** from `bioresearch-copilot` to `perturbevidence`. GitHub
redirects the old address, so `git pull` in an existing clone keeps working. To point the
clone at the new address, run
`git remote set-url origin https://github.com/Danny4277/perturbevidence.git`. Renaming your
local folder is optional.

**Upgrading from v0.1.1: recommended, a fresh virtual environment.** The Python
distribution is now called `perturbevidence`. A new environment avoids any leftover entry
from the old name. In the folder you cloned:

```bash
git pull
deactivate 2>/dev/null; rm -rf .venv src/bioresearch_copilot.egg-info   # Windows: delete both folders in Explorer
python3.12 -m venv .venv && source .venv/bin/activate                    # Windows: see "Windows" above
python -m pip install --upgrade pip
pip install -e ".[dev,app]"        # or the extras you installed before
python scripts/verify_offline.py
```

Your `.env`, the `data/` folder and any literature index are outside `.venv` and are kept.

**Alternative: upgrade in place.** In your existing environment, run `git pull`, then the
same `pip install -e ".[...]"` command you used before. `pip list` may still show an old
`bioresearch-copilot` entry. It is harmless and changes nothing the app does. To remove it,
run `pip uninstall bioresearch-copilot`, then delete the leftover build folder
`src/bioresearch_copilot.egg-info` in your clone.

## Troubleshooting

Run `python scripts/doctor.py --network` first: each failed check prints a fix. Problems
with installing, starting the app and generating reports, with the messages the app shows,
are in [troubleshooting.md](troubleshooting.md). For a first walk through the app, see the
[tutorial](tutorial.md).
