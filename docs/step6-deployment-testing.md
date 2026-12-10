# v0.1.1 Step 6: controlled deployment testing on Streamlit Community Cloud

A **private** test deployment of the hosted app, to measure it on the real platform and
check every hosted behaviour once, with as few real API requests as possible. Not a
release: no public URL, no announcement, no visibility change. Results are filled in below
as they are measured. The bundle and hosted mode are [Step 5](hosting.md).

## What this step adds to the app

- **Real progress during generation.** The pipeline now reports what it is doing as it
  does it (`run_research(events=...)`): each Europe PMC query, each batch of new abstracts
  being embedded, ranking, every outbound Gemini request (retries included, refusals not),
  a second attempt after malformed output, and validation. The status box shows those
  lines (*Searching Europe PMC: query 2 of 4…*, *Embedding 25 abstracts from query 2 of 4
  (EmbeddingGemma on CPU)…*, *Waiting for Gemini (request 2)…*). The events cannot change
  a report: an exception in the callback is swallowed, and a test shows the report is
  identical with or without them.
- **Resource metrics** (`app/diagnostics.py`), because Community Cloud shows logs but no
  memory or CPU figures. One `biocopilot.metrics` line at process start and, per fresh
  report, one line per stage and a summary to the app's log: wall time, CPU utilisation
  (CPU seconds ÷ wall seconds; 1.0 is one busy core), process RSS and peak, the number of
  Gemini requests actually sent, and the container's own memory limit, usage and CPU quota
  read from its cgroup. **No question, report text, key, token, IP address or session
  identifier is logged** (tested with a marker question and fabricated keys).
- **`BIOCOPILOT_DIAGNOSTICS = "1"`** (a secret) shows the same figures in a sidebar
  expander for the testing period, so they can be read without log access. Off by default;
  to be removed from the secrets before any public use.
- Tests show that **nothing from a report outlives it**: over consecutive reports every
  per-report index is freed, so memory should not grow report by report — which the
  deployment then checks for real.

## Deployment setup (owner actions)

These need the owner's accounts and credentials; Claude does not enter keys or tokens.

1. **Gemini project.** In Google AI Studio, a project used only for this app, on the free
   tier, with **no Cloud billing account linked** (check in the Google Cloud console under
   Billing). Create an API key in it.
2. **Verify the quota.** In AI Studio, read the project's rate limits for
   `gemini-3.8-flash`: requests per minute and **requests per day** (RPD). Set
   `BIOCOPILOT_SHARED_DAILY_REQUESTS` below the RPD (suggested: the lower of 100 and
   80 % of RPD, rounded down), and record the figures below.
3. **Hugging Face.** A fine-grained, read-only token for an account that has accepted the
   EmbeddingGemma terms, scoped to `google/embeddinggemma-300m`.
4. **Streamlit Community Cloud.** Sign in with GitHub. The repository is **private**, so
   Community Cloud asks for GitHub's `repo` scope to deploy from it; an app from a private
   repository is **private to the workspace's developers** and invited viewers. Only one
   private app is allowed at a time. No visibility change is needed.
5. **Create the app**: repository `Danny4277/bioresearch-copilot`, branch
   `step6-deployment-testing`, main file `app/streamlit_app.py`, *Advanced settings* →
   Python **3.12**, and Secrets:

   ```toml
   BIOCOPILOT_HOSTED = "1"
   GEMINI_API_KEY = "<the dedicated project's key>"
   HF_TOKEN = "<the read-only token>"
   BIOCOPILOT_SHARED_DAILY_REQUESTS = "<below the verified RPD>"
   BIOCOPILOT_MAX_CONCURRENT_GENERATIONS = "1"
   BIOCOPILOT_DIAGNOSTICS = "1"
   ```

## Test plan

Every row names the real requests it costs. Total: **at most 8 Gemini requests** (one per
report unless Gemini fails and the provider retries), plus 4 Europe PMC queries per fresh
report, plus one model download per cold start.

| # | Test | How | Gemini requests | Pass when |
| --- | --- | --- | --- | --- |
| 1 | Build | first deploy | 0 | log shows `app/requirements.txt`, `torch-2.15.0+cpu`, no `nvidia-` package; Python 3.12 |
| 2 | Historical example | open `?mode=example` | 0 | report and four tabs; diagnostics show no model loaded (RSS well under 0.5 GB) |
| 3 | Missing-secret wording | (covered offline; not repeated with real secrets removed) | 0 | — |
| 4 | Cold start | after a reboot, open the app, time to first page | 0 | page within a minute; `event=startup` line |
| 5 | Shared-key report, cold | suggested question 1 | 1 | `complete`; progress lines appear in order; model download + embedding + Gemini timed; validation summary present; both downloads open |
| 6 | Cache | same suggestion in a second browser session | 0 | served from cache with the original date; label in UI and both downloads |
| 7 | Fresh instead of cached | *Generate a fresh report* on the same suggestion | 1 | new report, counted against session and budget |
| 8 | Consecutive reports | suggested questions 2 and 3 in the same session | 2 | RSS after reports 2, 3, 4 does not climb report by report; session allowance reached after the third fresh report |
| 9 | Capacity: busy | press Generate in a second session while a report runs | 0 | *Another report is being generated right now* |
| 10 | Capacity: session limit | the fourth fresh shared report in one session | 0 | session notice; cached reports still open |
| 11 | Admin switches | set each switch in secrets, reload, then remove | 0 | shared-off and all-off notices; cached reports and the example still work |
| 12 | Personal-key report | owner enters their own key (Claude does not) | 1 | `complete`, `key_source: personal`; removing the key clears it |
| 13 | Quota notices | (covered offline with fixtures; not provoked for real — the free-tier quota is not exhausted on purpose) | 0 | — |
| 14 | Restart recovery | reboot from the dashboard; reopen; cached reports and counters are gone (documented), a fresh report works | 1 | `complete` after restart |
| 15 | Resource failure | temporarily put a wrong `HF_TOKEN` in secrets before the first report after a reboot, try one report, restore | 0 | *Hugging Face refused access*, no token shown, no Gemini request; works again after restoring |
| 16 | Scientific validation | inspect reports 5 and 7: verified excerpts, citation checks, decoder caveat, prediction tokens unchanged | 0 | all present and consistent with the offline behaviour |

## Results

Filled in during testing.

| Item | Value |
| --- | --- |
| Deployment URL | — |
| Verified quota (RPM / RPD, model, date read) | — |
| Daily budget set to | — |
| Container memory limit / CPU quota (from cgroup) | — |

<!-- RESULTS -->
