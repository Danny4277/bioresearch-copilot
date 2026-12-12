# Troubleshooting

Start with the setup doctor. It checks your install and prints a fix for every problem it
finds. It never sends a Gemini request and never prints a key.

```bash
python scripts/doctor.py --network
```

Messages in the app say what happened and **whether anything was sent**. The titles below
are the ones the app shows.

## Installing

| Symptom | Cause and fix |
| --- | --- |
| `pip` downloads several GB of `nvidia-*` packages (Linux) | The default Linux PyTorch build includes CUDA. Install the CPU build first: `pip install torch --index-url https://download.pytorch.org/whl/cpu`, then the app ([install.md](install.md)). `doctor.py` flags a CUDA build. |
| `No matching distribution found for torch` (Intel Mac) | Current PyTorch releases publish no Intel macOS builds. The historical example works (`pip install -e ".[dev,app]"`); for live reports use an Apple silicon Mac, Linux or Windows. |
| `python3.12: command not found` / `py -3.12` not found | Install Python 3.12 ([install.md](install.md#1-get-python-312)). Other versions from 3.10 may work but are not what the release is tested on. |
| PowerShell refuses to run `Activate.ps1` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or use `.venv\Scripts\activate.bat` from Command Prompt. |
| `verify_offline.py` reports the prediction files as modified | They must be byte-identical to the committed ones: `git checkout -- benchmarks/gpu_reference`. On Windows, clone with the repository's `.gitattributes` in place (any clone from this release has it), which keeps their line endings unchanged. |

## Starting the app

| Symptom | Cause and fix |
| --- | --- |
| The sidebar says *not found* next to the API key | The key is not where the app looks. Set `GEMINI_API_KEY` in the same terminal before `streamlit run`, or put it in `.streamlit/secrets.toml` and restart the app. **Nothing loads a `.env` file.** Or use Personal API key mode. |
| The app shows a terms box, "shared free-tier key" or "Shared key today" on your own computer | Hosted mode is on. Unset `BIOCOPILOT_HOSTED`, and check that `.streamlit/secrets.toml` was made from `local-secrets.toml.example`, not the hosted template. |
| The sidebar says *Index: not found* | Index retrieval is selected but there is no index. Unset `BIOCOPILOT_INDEX` and `BIOCOPILOT_RETRIEVAL` (runtime retrieval needs no index), or build one with `scripts/literature_index.py`. |
| *sentence-transformers is missing* / *The Gemini SDK is missing* | Install the extras: `pip install -e ".[embeddings,llm,app]"`. |
| Port 8501 is already in use | Another Streamlit app is running. Stop it, or `streamlit run app/streamlit_app.py --server.port 8502`. |

## Generating a report

| What the app shows | What happened | What to do |
| --- | --- | --- |
| *The embedding model … could not be downloaded: Hugging Face refused access* | Your Hugging Face account has not accepted the EmbeddingGemma terms, or you are not logged in, or an old `HF_TOKEN` overrides your login | Accept the terms at https://huggingface.co/google/embeddinggemma-300m while signed in, run `hf auth login`, and check with `doctor.py --network`. No Gemini request was sent. |
| *… could not be downloaded (network problem)* | No connection to Hugging Face during the first download | Try again; the model (1.26 GB) is downloaded once. |
| A warning that **literature coverage is incomplete** | One or more Europe PMC queries failed, timed out or ran past the 150 s search budget; the report lists which | The report was still written from the papers that arrived and says so on every page, in both exports. Europe PMC is sometimes slow or briefly unavailable: try again later for full coverage. |
| No papers at all | Europe PMC was unreachable for every query | Gemini is not called when there is no evidence, so no request is used. Try again later. |
| *The Gemini API key was rejected* / *Your personal API key was rejected* | The key is wrong, deleted or restricted | Create or copy the key again in Google AI Studio. A rejected key is never retried; a rejected personal key is forgotten at once. |
| *The daily Gemini quota for your key's project is used up* | Google answered that your project's daily quota is exhausted | Live reports with that key pause until the reset Google gives (midnight Pacific; the app shows the time when it can be computed). Restarting the app clears the pause, but not Google's quota. Personal API key mode with a different project's key still works. |
| *Gemini is busy right now — this limit is temporary* | A per-minute rate limit | Wait a minute and press Generate again. |
| *Gemini had a temporary server error* / *The Gemini request timed out* | A 5xx answer, or no answer within 300 s | Each transient failure is retried, up to four attempts in all; if all fail, try again later. Every attempt counts as a request. |
| *Gemini denied access for this key's project* / *… a billing problem* | A project setting at Google | Check the project in Google AI Studio or the Cloud console. |
| *Another report is being generated right now* | The app generates one report at a time | Wait for the other report (possibly in another browser tab) to finish. |
| *Live reports with the configured key are switched off* / *New reports are switched off* | `BIOCOPILOT_DISABLE_SHARED_GENERATION` or `BIOCOPILOT_DISABLE_ALL_GENERATION` is set | Unset it and restart the app. |
| *Questions are limited to 2,000 characters* | The question is too long | Shorten it; nothing was sent. |
| The status box sits on *Waiting for Gemini* for minutes | Gemini is slow; in testing a single request took between 45 s and 230 s | Leave it: each request times out at 300 s and the whole generation at 420 s, and the app then says so. |
| Report status *insufficient evidence* | Gemini judged the retrieved abstracts too weak to support conclusions | That is a result, not an error. Try a narrower question, or **Look for disagreement**. |

## Reports and exports

| Symptom | Cause and fix |
| --- | --- |
| Items listed as removed under *Validation* | A citation pointed to a paper that was not retrieved, a quotation was not found word for word, or a gene was not in the prediction. The item was removed before display and is listed so you can see what Gemini wrote. |
| Two runs of the same question give different reports | Europe PMC's results change over time, and Gemini's output varies. The Provenance tab records queries, paper counts, models and prompt checksums for each run. |
| A downloaded report contains full abstracts | Exports of your own live reports include the abstracts Europe PMC returned. Keep them for your own research; remove the abstracts or check each article's licence before publishing one ([licensing.md](licensing.md)). |

## Still stuck

Open an issue with the **Bug report** template, and include the output of
`python scripts/doctor.py` (it contains no credentials). **Never paste an API key or token
into an issue**; for a security problem, follow [SECURITY.md](../SECURITY.md) instead.
