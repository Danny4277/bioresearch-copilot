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
   BIOCOPILOT_SHARED_DAILY_REQUESTS = "16"   # 80 % of the verified 20 RPD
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

## Results (2026-12-10)

| Item | Value |
| --- | --- |
| Deployment | `bioresearch-copilot.streamlit.app`, **private**: deployed from the private repository; branch `step6-deployment-testing`, `app/streamlit_app.py`, Python 3.12.16 |
| Gemini project | dedicated free-tier project, no linked billing account (owner-verified) |
| Verified quota, `gemini-3.8-flash` | 5 RPM, 250,000 TPM, **20 RPD** (read by the owner in AI Studio) |
| Daily budget set to | **16** shared-key requests (80 % of RPD) |
| Container (from its cgroup) | **3,072 MB** memory limit; **no CPU quota**, 16 CPUs visible |
| Real Gemini requests used in testing | **5 of the 8 allowed** (3 reports; two had a fast first-attempt failure and one retry) |
| Cost | $0 |

### Privacy

Requests without a Streamlit sign-in to the app, `?mode=example`, the health check
(`/_stcore/health`), the live connection (`/_stcore/stream`) and static files are all
redirected (303) to Streamlit's sign-in at `share.streamlit.io`. Only `/-/build`, Streamlit's
own empty page shell with no app content, answers without sign-in. Signed in as the owner,
the app opens.

### Measurements

Figures from the app's `biocopilot.metrics` log lines and the status box. CPU use is CPU
seconds ÷ wall seconds (1.0 = one core).

| | Report 1 (before fixes, cold) | Report 2 (before fixes) | **Report 4 (after fixes, cold)** |
| --- | --- | --- | --- |
| Model download and load | ≈ 37 s | — (loaded) | ≈ 28 s |
| Europe PMC search | 44.9 s · 2 of 4 queries failed | 48.8 s · 3 of 4 failed | **35.8 s · 4 of 4** |
| Embedding | 22.5 s at 7.2 cores (49 abstracts) | 11.6 s at 7.0 cores (25) | **26.9 s at 7.9 cores (98)** |
| Ranking | 0.7 s | 0.6 s | 0.5 s |
| Gemini | 229.6 s, 1 request | 76.7 s, 2 requests | 59.3 s, 2 requests |
| Validation | < 0.1 s | < 0.1 s | < 0.1 s |
| End to end (status box) | 335 s | 138 s | **151 s** |
| Papers ranked | 49 | 25 | **98** |
| Process RSS: after model load / peak / after report | 964 / 1,670 / 1,581 MB | — / 1,670 / 1,581 MB | 970 / **1,681** / 1,628 MB |
| Container memory (cgroup) | at the 3,072 MB limit | 2,923 MB | at the 3,072 MB limit |

- **Memory does not grow report by report**: process RSS was 1,581 MB after report 1 and
  1,581 MB after report 2 in the same process. Peak with full coverage (98 abstracts):
  1,681 MB, 55 % of the container limit.
- The **container's memory counter sits at its limit** during reports, but it was already
  1.9–2.0 GB at startup with the app process at 193 MB: most of it is the platform's and the
  file cache (installed packages, the model download), which the kernel reclaims. No
  out-of-memory restart occurred. It leaves no measurable headroom figure, though.
- **CPU is not a constraint**: no quota; embedding uses about 7–8 cores, so 98 abstracts
  embed in 27 s (2.5–3 minutes on the 2-CPU test container of Step 5). Search and Gemini
  are waiting time (0.01 cores).
- **Latency is set by external services**: Europe PMC answered single requests in
  0.9–22 s and was fully unavailable (503 *Search service is temporarily unavailable*) for a long period, still down when checked every 2 minutes from 05:13 to 08:16 UTC on 2026-12-11; Gemini took 57–230 s per request.
- Cold start after a reboot: dependencies ready 28 s after *Reboot*; the example opens in
  2.2 s; the first live report then loads the model in about 28 s. Idle app: 193 MB.

### Verified functionality

| # | Test | Result |
| --- | --- | --- |
| 1 | Build | ✅ `app/requirements.txt` via uv, `torch 2.15.0+cpu`, Python 3.12.16 (Cloud warns that several requirement files exist and picks `app/requirements.txt`, as intended) |
| 2 | Historical example | ✅ four tabs, both downloads, no model loaded (≈ 207 MB); provenance complete on the host: commit `458013840454`, not modified, three checksums |
| 4 | Cold start | ✅ 28 s to dependencies, startup log line, example in 2.2 s |
| 5 | Shared-key report | ✅ after the fixes: complete, 4 of 4 queries, 98 papers, 2/2 excerpts verified, 0 validation issues, prompt v2, real progress lines in order |
| 6 | Cache | ✅ a complete report is served in a new session with its original date and the label in the UI and both exports; no request |
| 7 | Fresh instead of cached | ✅ *Generate a fresh report* bypassed the cache (report 2) |
| 8 | Consecutive reports | ✅ no RSS growth between reports in one process |
| 9 | Capacity: busy | ✅ a second session got *Another report is being generated right now … nothing was sent* |
| — | Budget accounting | ✅ every request counted, retries included (16 → 15 → 13; 16 → 14) |
| 14 | Restart recovery | ✅ after a reboot the app runs the new code; counters and cache start empty, as documented |
| 16 | Scientific validation | ✅ excerpts verified in every report (4/4, 3/3, 2/2), no items dropped, no issues; decoder caveat and prediction tokens unchanged; evidence strength stated honestly (limited, insufficient) |
| — | Incomplete coverage (live, during a Europe PMC outage) | ✅ warning in the app, provenance, both exports and limitations; Gemini not called; not cached (a new session ran its own search); no request used |
| 12 | Personal-key report | ⏳ the owner's run fell in the Europe PMC outage: 0 papers, so Gemini was correctly not called (*insufficient evidence*, 0 requests). To repeat once Europe PMC is back (1 request) |
| 15 | Hugging Face failure | ✅ with `HF_TOKEN` set to an invalid value and a reboot onto a freshly provisioned machine (process at 194 MB, no model in memory): *The embedding model google/embeddinggemma-300m could not be downloaded: Hugging Face refused access. The administrator needs a valid read token (HF_TOKEN)…* after 18 s. No Gemini request (budget 16 of 16), no report or export produced, no token or key in the page or the log, the slot released (a second session got the same message, not *busy*), the historical example still opens with its tabs and downloads |
| 10, 11, 13 | Session limit, admin switches, quota notices | covered offline; not repeated live (to save requests and avoid touching secrets) |

### Failures found and fixed during testing

1. **Europe PMC timeouts cut literature coverage** to 49 and 25 papers (15 s per request,
   60 s per report). Fixed: 30 s per request, one retry after a timeout, 150 s of search
   time per report enforced across requests, pages, retries and waits; each report
   records `literature_coverage` and warns when it is incomplete.
2. **The cache accepted a reduced-coverage report.** Fixed: only complete retrieval is
   cached; cache version 2.
3. **No Gemini time limit** (one request took 230 s). Fixed: 300 s per request, client-side
   timeouts not retried, 420 s per report across retries; tested through a mocked
   transport.
4. **The landing page promised 1–2 minutes.** Fixed.
5. **A push leaves the running app broken until a reboot**: Streamlit reran the new main
   script with an already-imported old module (`ImportError`). Not a code fix: every code
   push to the deployed branch needs a reboot from *Manage app*.
6. A mixed-type column in the provenance table logged an Arrow warning. Fixed.

### Remaining limitations

- **Europe PMC availability decides whether a report is complete.** During an outage
  every report is *insufficient evidence* with no Gemini request; slow periods can still
  cut queries short (now visible and never cached). There is no second provider, by
  design.
- **Gemini latency varies widely** (57–230 s observed), and the first attempt failed fast
  twice in three reports before a successful retry. The cause is not recorded when the
  retry succeeds; each such report costs 2 of the 16 daily requests.
- **With 20 RPD the shared key serves about 8–16 reports a day**; counters and the cache
  reset on every restart, so a day's real total can exceed the app's budget across
  restarts (Google's 20 RPD remains the hard limit).
- **One restart was not initiated from this testing session**: the log shows the app
  starting on a new container at 23:36 UTC on 2026-12-10. Its cause is not established
  from the available evidence. Any restart clears the cache and counters.
- **Non-blocking:** a failure while loading resources (such as the Hugging Face refusal)
  writes no `biocopilot.metrics` line, because it happens before the report's meter
  starts. The visitor still sees the clear message, and no request is sent; only the
  metrics log misses the attempt.
- The container memory counter runs at its limit during reports (see above); process
  memory is 55 % of it.

### Release checklist (before any public use)

- [ ] Personal-key report with complete retrieval (1 request)
- [x] Hugging Face invalid-token test (0 requests)
- [x] Real `HF_TOKEN` restored and the app rebooted; EmbeddingGemma loads again (≈ 32 s on a
  new container, process 1,360 MB) and the historical example works
- [ ] Owner review of these results; PR #16 merged only after that
- [ ] `BIOCOPILOT_DIAGNOSTICS` removed from the secrets
- [ ] Deploy from `main` after the merge, then reboot; re-check the example and one cached report
- [ ] Decide the public budget (16 of 20 RPD) and whether the shared key stays enabled
- [ ] Visibility change, release and announcement only with the owner's explicit approval
- [ ] GitHub Pages considered separately
