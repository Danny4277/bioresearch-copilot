# Hosting on Streamlit Community Cloud (v0.1.1 Step 5)

Merged to `main` as PR #15, merge commit `727c235` (2026-12-09), after three pre-merge
checks: batch-size consistency (§2.2), provenance without git (§2.1), and both CI jobs green.

How the app is prepared to run on Streamlit Community Cloud at no cost: what the bundle
contains, what hosted mode enforces, how secrets are configured, what it costs in memory
and time, the deployment checklist, and troubleshooting. **The app has not been deployed**;
deploying is a separate, approved step.

> **Status (2026-12-11).** The app was later deployed privately for testing
> ([step6-deployment-testing.md](step6-deployment-testing.md)), and v0.1.1 is released
> local-first: researchers install it themselves ([install.md](install.md)), and the
> private deployment is kept for demonstrations. There is no public deployment.
>
> **Deploying it for other people.** Whoever deploys the app for others operates a Gemma
> "Hosted Service" (EmbeddingGemma runs on the server) and a Gemini API client, under their
> own agreements with Google. `BIOCOPILOT_HOSTED=1` switches on what this project provides
> for that: the [terms of use](../TERMS_OF_USE.md) with the Gemma use restrictions,
> accepted before the first live report in each session; the shared-key budget, session
> allowance and report cache; and the hosted wording. Read
> [licensing.md](licensing.md) and [data-privacy.md](data-privacy.md) first, including the
> Gemini API's regional restriction on unpaid services.

Plan A from the [hosting plan](hosting-plan-v0.1.1.md) is unchanged: CPU EmbeddingGemma for
retrieval, the precomputed CellGemma prediction, Gemini free tier for synthesis, prompt
`research-report-v2` and the validation as they are. No Gemini embeddings, no BM25, no
other literature source.

**Cost: $0, by construction.** Streamlit Community Cloud is free. The shared Gemini key
belongs to a dedicated Google AI Studio project on the free tier with **no Cloud billing
account linked**, so nothing can be charged; the app's limits
([Step 4](step4-limits-and-cache.md)) are a courtesy brake on top, not the safeguard.
There is no paid fallback anywhere in the code. The Hugging Face token is a free read
token.

## 1. The bundle

| Item | What |
| --- | --- |
| Entrypoint | `app/streamlit_app.py` |
| Dependencies | `app/requirements.txt`, pinned. Community Cloud searches the entrypoint's directory before the repository root and uses the first dependency file it finds, so this file is used there while the root `requirements.txt` and `pyproject.toml` keep serving local installs unchanged.¹ |
| Python | **3.12**, Community Cloud's default.² Chosen in *Advanced settings* at deploy time; changing it later means deleting and redeploying. |
| PyTorch | **CPU-only**: `torch==2.15.0+cpu`, found through `--find-links https://download.pytorch.org/whl/cpu/torch/`. The default Linux wheel brings CUDA libraries the host cannot use. `--find-links` adds only the torch wheels: an `--extra-index-url` would make uv (which Cloud tries before pip¹) take numpy and others from PyTorch's index too, where the pinned versions do not exist — tested, it fails. |
| Installed size | 1.5 GB with uv, 1.8 GB with pip (`site-packages`, Debian 11, x86_64). No `nvidia-*` package. |
| Theme | `.streamlit/config.toml` (the deep-blue identity), unchanged. |
| Secrets | **None in the repository.** `.streamlit/secrets.toml.example` holds placeholders only; `.streamlit/secrets.toml` is git-ignored. |
| Not in the repository | No literature index, no abstracts, no embeddings, no model weights, no credentials. Enforced by `tests/test_hosting_mode.py`. The committed `.npy` files are the CellGemma reference arrays under `benchmarks/gpu_reference/`, unchanged. |

¹ <https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies>
("Community Cloud will search the directory where your entrypoint file is, then it will
search the root of your repository"; it "will attempt to process `requirements.txt` with
`uv`, but will fall back to `pip` if needed"). Read 2026-12-09.
² <https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy>
("Streamlit Community Cloud defaults to version 3.12"). Read 2026-12-09.

## 2. Hosted mode

`BIOCOPILOT_HOSTED = "1"` (a secret, or an environment variable) turns it on. Everything
below is enforced on the server, whatever the browser sends (`app/hosting_mode.py`).

| Rule | Hosted | Local install |
| --- | --- | --- |
| Literature index | **Built per report in memory** from a live Europe PMC search, ranked with EmbeddingGemma, discarded with the report. `data/index` is neither read nor written. | `data/index` on disk, as before |
| Index saving | **Off, and cannot be turned on**: the toggle is disabled and the server forces it off | Optional, off by default |
| Europe PMC search | **Always on** (there is no index without it) | Optional |
| Retrieval bounds | ≤25 papers and ≤2 result pages per query, **30 s timeout per request and 1 retry after a timeout or a 429/5xx answer, 150 s of search time per report** across every request, page, retry and wait (embedding between queries is not counted). Revised in Step 6 from 15 s and 60 s, which lost 2–3 of 4 queries on the deployed app. A query that fails, is cut short or is not run makes the report's `literature_coverage` *incomplete*: the app and both exports warn, and the report is never cached. | unbounded paging, 30 s timeout, 3 retries (unchanged) |
| Abstracts given to Gemini | 4–20 (default 12), clamped on the server | the same |
| Embedding batch size | 8 (lower peak memory; same embeddings) | 32 |
| Limits and cache | [Step 4](step4-limits-and-cache.md): concurrency 1, daily budget, per-session allowance, switches, cache | not shown |
| Cache identity | includes the retrieval bounds and embedding model in place of the index file hash | — |

**Bypass attempts tested** (`tests/test_hosting_mode.py`): a tampered session that sets
saving on, search off and `k` out of range; URL parameters `save`, `fetch`, `k`, `hosted`,
`BIOCOPILOT_HOSTED`, `BIOCOPILOT_DISABLE_ALL_GENERATION`, `key_source` and an unknown
`mode`. The app reads only `mode` and `tab` from the URL; settings are enforced after the
widgets are read; the report records search on and the shared key; nothing is saved.

**Lazy loading.** Opening any page — the example, live, personal key or install — imports
no model library and no Gemini SDK, reads no credential and opens no connection (tested in
a fresh interpreter per page with sockets refused and no keys). torch, sentence-transformers
and EmbeddingGemma load on the **first live report** after the app starts, and are then
reused (`st.cache_resource`). The Gemini client is built on the first live report too.

**The historical example** needs no model, credential or network in any mode, hosted or
local.

### 2.1 Provenance without git

A report's prediction provenance — model, decoding, accelerator, framework, the sha256
of every prediction file, and the commit that last changed the reference run — does not
depend on the host having `git`. With git, the commit and the "modified since commit" flag
come from `git log` and `git status` as before. Without it (the binary or the `.git`
folder missing), or in a **shallow clone** — where `git log` can only name the clone's tip,
which is wrong (found when CI's depth-1 checkout reported its own head) — they come from the committed `src/pipelines/reference_manifest.json`, and
"modified" is decided by comparing each file's sha256 with the manifest's. A test keeps the
manifest equal to what git says, and a test shows the provenance — and so the cache
identity — is identical either way. If both were missing, the commit would read *unknown*
and everything else would remain.

### 2.2 Embedding batch size

Batch 8 (hosted) and 32 (local) give the same embeddings and the same ranking. Checked with
`scripts/check_embedding_batches.py` on the 98 abstracts of one real bounded search plus
the six ranking texts, with EmbeddingGemma on CPU:

| Environment | Max element difference | Lowest cosine, same text | Selected evidence (E1–E12) and order | Top 8 per ranking text | Full order per ranking text | Best-score difference |
| --- | --- | --- | --- | --- | --- | --- |
| Linux x86_64, Python 3.12, `torch 2.15.0+cpu` (the hosted bundle) | 7.8 × 10⁻⁷ | 0.99999994 | identical | identical (6/6) | identical (6/6) | 0.0 |
| macOS arm64, Python 3.14, torch 2.15.0, CPU | 2.3 × 10⁻⁷ | 0.99999988 | identical | identical (6/6) | identical (6/6) | 0.0 |

The differences are float32 rounding from padding to different batch lengths, far below
the gaps between ranked papers' scores (the scores in a report are rounded to 4 decimal
places and came out equal). The abstracts were fetched once and reused for both batch
sizes; they were not committed.

## 3. Secrets

Set in Community Cloud under the app's **Settings → Secrets** (TOML), never in the
repository. Template: [`.streamlit/secrets.toml.example`](../.streamlit/secrets.toml.example).

| Secret | Required | What |
| --- | --- | --- |
| `BIOCOPILOT_HOSTED` | yes | `"1"`: hosted mode |
| `GEMINI_API_KEY` | for shared-key reports | from the **dedicated free-tier project with no billing account linked** |
| `HF_TOKEN` | for any live report | a **fine-grained, read-only** Hugging Face token for an account that has accepted the EmbeddingGemma terms, scoped to `google/embeddinggemma-300m` |
| `BIOCOPILOT_SHARED_DAILY_REQUESTS` and the other limits | no | [Step 4](step4-limits-and-cache.md). Set below the project's verified free-tier quota: 20 requests a day for `gemini-3.8-flash` on the project used in testing, so **10** for a deployment for others ([runbook](release/v0.1.1-deployment-runbook.md)). |
| `BIOCOPILOT_DISABLE_SHARED_GENERATION`, `BIOCOPILOT_DISABLE_ALL_GENERATION` | no | administrator switches; take effect on the next interaction |

**How they are read.** Each name is looked up in the environment first, then as a
top-level key of `st.secrets` (`app/hosting_mode.setting`). The app does not rely on
Community Cloud copying secrets into environment variables, which its secrets page does
not state.³ Values are read inside the functions that use them — the Gemini key in the
shared provider's constructor, the HF token in the model download — never passed as
`st.cache_resource` arguments (which would make them cache keys), never written to
`os.environ`, never put in a report, export, provenance block, log line or cache identity.
Error text is scrubbed of every configured secret value as well as credential-shaped
strings before it is shown. The HF token is passed to the download only; the embedder
object does not keep it.

³ <https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management>, read 2026-12-09.

**Missing secrets** are explained on the page, not as errors: no Gemini key → *No Gemini
API key is configured on the server*, and Generate stays off in the shared-key mode; no HF
token → *No Hugging Face token is configured, so the embedding model cannot be
downloaded*, and both live modes stay off. The example, cached reports and install
instructions work regardless.

**Resource failures** at the first report get a specific message without the token:
Hugging Face refusing access (gated model, bad token), model not found, network failure
during the download, out of memory, a missing package. Each is tested with the token and
key planted in the exception text.

## 4. Measurements

`scripts/measure_hosting.py` runs the stages a cold hosted app meets, in one process, and
reports wall time and memory (peak `ru_maxrss`; on Linux also current RSS).
`scripts/check_hosting_bundle.sh` runs it in a clean container that approximates Community
Cloud: **Debian 11 (bullseye)**,⁴ Python 3.12, the dependency file Cloud would choose,
installed with uv, a fresh clone of the branch (no index, no secrets), and Cloud's published
ceiling of **2 CPUs and 2.7 GB** of memory⁵ enforced with `--cpus 2 --memory 2700m`.

Retrieval was the real, bounded Europe PMC search for one report (four queries, 97 unique
papers). EmbeddingGemma came from a read-only local copy of the weights. The **report**
stage is the whole pipeline with the **mock** LLM: retrieval replayed from the previous
stage, embedding into a fresh runtime index, ranking, prompt and validation. **No Gemini
request was made**; Gemini's own latency is taken from the recorded v0.1.0 live report
(77.4 s, `gemini-3.8-flash`, 2026-12-05) and is not re-measured.

⁴ <https://docs.streamlit.io/deploy/streamlit-community-cloud/status> ("Community Cloud
uses Debian 11"). ⁵ <https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app>
("as of February 2024": CPU 0.078–2 cores, memory 690 MB–2.7 GB). Both read 2026-12-09.

**Linux arm64, native, 2 CPUs, 2.7 GB** — the representative run for CPU cost:

| Stage | Batch 32: time | peak RSS | Batch 8 (hosted): time | peak RSS | current RSS after |
| --- | --- | --- | --- | --- | --- |
| Startup (Streamlit + app modules) | 1.8 s | 174 MB | 1.8 s | 173 MB | 173 MB |
| Example page rendered | 0.3 s | 193 MB | 0.3 s | 191 MB | 191 MB |
| EmbeddingGemma loaded | 7.2 s | 928 MB | 6.8 s | 926 MB | 917 MB |
| Europe PMC retrieval (97 papers) | 28.0 s | 928 MB | 36.8 s | 926 MB | 917 MB |
| Embedding 97 abstracts + 6 ranking texts | 161.6 s | **2,107 MB** | 157.4 s | **1,608 MB** | 1,524 MB |
| Whole report, mock LLM | 197.8 s | 2,107 MB | 174.9 s | **1,691 MB** | 1,530 MB |

The server itself: `/_stcore/health` answered **0.9 s** after `streamlit run`, idle at
**64 MB** RSS, no errors in its log, with no secrets configured.

**Linux x86_64 under emulation** (Docker on Apple silicon; timings are inflated by the
emulation, memory is comparable): see the table in
[§4.1](#41-x86_64-under-emulation). **macOS arm64** (Python 3.14, EmbeddingGemma on the
Apple GPU through MPS, so not a CPU figure): model 4.3 s and 1,176 MB peak; retrieval
16.1 s; embedding 4.6 s; whole report with the mock LLM 5.6 s.

**What this means.**

- **Memory fits, with room.** One report peaks at about **1.7 GB** with batch 8, under
  the 2.7 GB ceiling; batch 32 reached 2.1 GB, which is why hosted mode uses 8. The idle
  app is about 64 MB until the first live report loads the model (~0.9 GB resident from
  then on). The 690 MB *minimum* in Cloud's envelope is below what a live report needs, so
  if the app is ever held near that floor, live reports would fail with the out-of-memory
  message while the example keeps working.
- **Latency is the binding constraint.** On 2 CPUs, embedding one report's ~100
  abstracts takes **about 2.5–3 minutes**. With the search (~30 s) and Gemini (~80 s, from
  the recorded report) a fresh hosted report is **about 4–5 minutes** at Cloud's maximum
  CPU share, longer if the app is throttled toward its 0.078-core minimum, plus a one-time
  model download after each wake. The page says so before Generate. Cached suggested
  questions open at once. With concurrency 1, a second visitor sees the "busy" notice for
  that long.
- **What would shorten it is a retrieval change** — fewer papers per query, truncating
  abstracts before embedding, ranking titles first, or Plan B — and each changes what the
  model ranks. None is made here: per the plan, any of them needs its own evaluation and
  your approval. Measuring on Cloud itself (Step 7 of the plan) is the first input to that
  decision.

### 4.1 x86_64 under emulation

The same check on `linux/amd64` (Cloud's likely architecture), run under emulation on
Apple silicon. It proves the bundle installs and runs on x86_64; its times are not
representative.

Batch 8 (hosted), 2 CPUs, 2.7 GB, Debian 11, Python 3.12, `torch 2.15.0+cpu`, no
`nvidia-*` package, 1.5 GB installed; image built in 65 s; server healthy 1.7 s after
start, idle at 78 MB.

| Stage | Time | Peak RSS | Current RSS after |
| --- | --- | --- | --- |
| Startup | 3.1 s | 213 MB | 213 MB |
| Example page rendered | 0.6 s | 238 MB | 238 MB |
| EmbeddingGemma loaded | 11.1 s | 1,006 MB | 996 MB |
| Europe PMC retrieval | 60.7 s | 1,006 MB | 1,003 MB |
| Embedding + ranking | 197.3 s | 1,702 MB | 1,702 MB |
| Whole report, mock LLM | 215.4 s | **1,812 MB** | 1,812 MB |

In this run one of the four Europe PMC queries timed out at 15 s; the bounded search
recorded it in the report's retrieval record and went on with the 75 papers the other
three returned, which is the intended behaviour. The suite on these pins: 365 passed. The
three tests that read git (provenance commit, tracked files, ignored secrets file) could
not run there, because a Debian mirror refused the `git` package. Provenance no longer
needs git (§2.1); the two repository-inspection tests skip without it.

### 4.2 Reproduce

```bash
python scripts/measure_hosting.py
```

```bash
MODEL_DIR=~/.cache/huggingface/hub/models--google--embeddinggemma-300m LIVE_RETRIEVAL=1 PLATFORM=linux/arm64 scripts/check_hosting_bundle.sh
```

The first is offline (hashing embedder, fixture papers). The second needs Docker and a
local copy of the gated weights (from a prior `hf auth login`); it sends four Europe PMC
queries and no Gemini request. CI's `hosting-bundle` job installs `app/requirements.txt`
with uv on Python 3.12 in a clean Ubuntu runner, checks torch has no CUDA, runs the suite
and the offline measurement on every pull request.

## 5. Deployment checklist

Not done in this step. Each item is for the approved deployment step.

**Before deploying**

- [ ] The dedicated Google AI Studio project exists, is used for nothing else, and has
      **no Cloud billing account linked** (Google Cloud console → Billing → the project
      shows *no billing account*). Re-check after any change to the project.
- [ ] Read the project's **actual free-tier request quota** for the configured model in
      AI Studio, and set `BIOCOPILOT_SHARED_DAILY_REQUESTS` **below** it (10 for a
      20-requests-a-day project).
- [ ] Create the Gemini API key in that project. Do not reuse a key from another project.
- [ ] A Hugging Face account has accepted the EmbeddingGemma terms; create a
      **fine-grained read-only** token scoped to `google/embeddinggemma-300m`.
- [ ] Re-read the Gemini API terms and the free-tier data-use statement in
      [`data-privacy.md`](data-privacy.md); confirm the in-app wording still matches.
- [ ] `main` is green, including the `hosting-bundle` job; `scripts/verify_offline.py`
      passes; `.streamlit/secrets.toml` is absent from `git ls-files`.
- [ ] Decide the repository's visibility: Community Cloud deploys from a GitHub repository
      it can read, and making this one public is a publication decision.

**Deploy settings (share.streamlit.io → Create app)**

- [ ] Repository `Danny4277/bioresearch-copilot`, branch `main`, main file
      `app/streamlit_app.py`.
- [ ] *Advanced settings* → Python **3.12**.
- [ ] *Advanced settings* → Secrets: paste the template with real values for
      `BIOCOPILOT_HOSTED`, `GEMINI_API_KEY`, `HF_TOKEN` (and the budget).

**Right after deploying**

- [ ] The build log shows `app/requirements.txt` being installed and `torch-2.15.0+cpu`,
      and no `nvidia-` package.
- [ ] The example opens with no error; the sidebar reads *Index: built for each report
      from Europe PMC*.
- [ ] One suggested question as a fresh shared-key report: it completes; note the
      memory and time from the app's resource view and logs; the second visitor sees it
      as a cached report.
- [ ] Turn on `BIOCOPILOT_DISABLE_SHARED_GENERATION`, confirm the notice, turn it off;
      the same for `BIOCOPILOT_DISABLE_ALL_GENERATION`.
- [ ] Personal-key mode with a test key of your own: a report completes; removing the key
      clears it.
- [ ] Record the measured memory and latency in this document and decide A / B / C on
      that evidence (hosting plan, Step 7).

**To stop everything at once:** set `BIOCOPILOT_DISABLE_ALL_GENERATION = "1"` in the
secrets (fresh reports stop at the next interaction; the example and cached reports stay),
or delete the `GEMINI_API_KEY` secret, or revoke the key in AI Studio. Reboot or delete
the app from the Community Cloud dashboard to stop it entirely.

## 6. Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| Build fails resolving `numpy` (or another package) "on the PyTorch index" | an `--extra-index-url` was added for torch | keep `--find-links https://download.pytorch.org/whl/cpu/torch/` only |
| Build installs `nvidia-*` packages, or the image is several GB | torch resolved from PyPI instead of the `+cpu` wheel | check the `torch==…+cpu` pin and the `--find-links` line |
| Build uses the root `requirements.txt` (torch, scanpy, jupyter…) | entrypoint set to something other than `app/streamlit_app.py`, or `app/requirements.txt` missing | set the main file to `app/streamlit_app.py` |
| *No Gemini API key is configured on the server* | `GEMINI_API_KEY` missing from the secrets | add it; reboot not needed, reload the page |
| *No Hugging Face token is configured* | `HF_TOKEN` missing | add it |
| *Hugging Face refused access* | token invalid, expired, not scoped to the model, or the account has not accepted the EmbeddingGemma terms | accept the terms on the model page; create a new fine-grained read token |
| *could not be downloaded (network problem)* | Hugging Face unreachable during the first report after a start | retry in a few minutes |
| *The app ran out of memory* / the app restarts during a report | the container is below ~1.7 GB available | check the resource view; Plan B is the remedy if this persists (needs approval) |
| A report takes several minutes | expected on CPU (§4) | cached suggested questions open at once |
| *Another report is being generated right now* | concurrency limit of 1 | wait; raise `BIOCOPILOT_MAX_CONCURRENT_GENERATIONS` only if memory allows (embedding one report added about 0.7 GB above the loaded model) |
| *Incomplete literature coverage* warning | Europe PMC slow or down, or the 150 s search budget used up | retry later; the report states which queries failed, and it is not cached |
| *This app's daily budget for the shared key is used up* | the app's own counter, not Google's | restarts at midnight Pacific, or with the app |
| *Today's shared free-tier Gemini quota is used up* | the project's real daily quota | resets at midnight Pacific; personal keys still work |
| Counters and cache reset unexpectedly | the app slept (12 h without traffic⁶), rebooted or redeployed | expected: they are in memory |
| The provenance tab shows no source commit | neither `git` nor `src/pipelines/reference_manifest.json` is available | without git the commit comes from the committed manifest, checked against the files' sha256; restore the manifest (`scripts/write_reference_manifest.py`) |
| Changing the Python version has no effect | Cloud fixes it at deploy time | delete and redeploy the app² |

⁶ <https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app> ("All apps
without traffic for 12 hours go to sleep"), read 2026-12-09.

## 7. Local installation and the CLI

See [install.md](install.md). Since the local-first release, a local install uses the same
runtime retrieval by default (`BIOCOPILOT_RETRIEVAL`, `auto` keeps an existing index), and
the shared-key budget, session allowance, report cache and terms step apply only with
`BIOCOPILOT_HOSTED`. As at Step 5: `pip install -e ".[dev,app,llm,embeddings]"` and `requirements.txt` at the root
are untouched; `scripts/research_report.py` and `scripts/literature_index.py` behave as
before (tested). The one additive change to shared code: `europe_pmc.search` gained an
optional `max_pages` cap (default: none, as before), and the embedders an optional
`token` and `batch_size`.
