# v0.1.1 — free hosting: feasibility and implementation plan

**Status: plan only, approved for review. Nothing here is implemented.** No deployment, no
billing, no pipeline change, no new dependency has been made. v0.1.0 (`7430af2`) is
untouched, as are prompt `research-report-v2`, the validation rules, the scientific
caveats, the decoder caveats, the reference artifacts and the deep-blue identity.

Written 2026-12-05. Every external claim below names the page it came from and the date it
was read; several are time-sensitive and are marked **verify before building**.

## 1. What v0.1.1 is

One hosted instance of the existing app, plus the local path we already ship, offering
four ways in:

| # | Access method | Needs | Who pays |
|---|---|---|---|
| 1 | Hosted live report on our shared free-tier key | nothing | our free-tier quota |
| 2 | Hosted live report on the visitor's own key | a Gemini API key, pasted per session | the visitor's own project |
| 3 | Local install from GitHub with their own key | Python, a key, model access | the visitor |
| 4 | Historical example, hosted or local | nothing | nobody |

Method 4 must keep working whatever happens to 1, 2 and 3. It is the floor, not a
consolation prize: it is a complete, real report.

Not in this version: additional literature providers. **Semantic Scholar and any other
source is v0.2.0**, a separate stage.

## 2. Hosting feasibility

### 2.1 Hugging Face Spaces is ruled out

The Hub documentation states: "Static Spaces are free for everyone. Gradio and Docker
Spaces run on compute and require a paid plan to create: PRO for personal accounts, Team
or Enterprise for organizations." The SDK choices offered are Gradio, Docker and static
HTML — Streamlit is not among them. CPU Basic hardware (2 vCPU, 16 GB) carries no hourly
cost, but creating the kind of Space we would need requires a paid plan
(<https://huggingface.co/docs/hub/en/spaces-overview>, read 2026-12-05). A paid plan is
out of scope, so this option is closed.

### 2.2 Streamlit Community Cloud is the host

Free, deploys from a public GitHub repository, secrets held in its own dashboard. Its
published envelope, "as of February 2024" and subject to change "at any time without
notice": **CPU 0.078 cores minimum to 2 maximum, memory 690 MB minimum to 2.7 GB maximum,
storage 50 GB maximum**. Apps that exceed their limits "may slow down from throttling or
become nonfunctional"
(<https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app>, read
2026-12-05).

### 2.3 What we actually need, measured

Measured on this machine on 2026-12-05 with the real EmbeddingGemma weights on CPU
(`ru_maxrss`, Python 3.14, torch 2.15.0, sentence-transformers 6.3.0):

| Stage | Peak RSS |
|---|---|
| bare interpreter | 12 MB |
| `+ torch` | 202 MB |
| `+ sentence_transformers` | 508 MB |
| `+ EmbeddingGemma loaded` | 956 MB |
| `+ one encode of 8 texts` | 1,136 MB |

Loading took 0.8 s once cached; encoding 8 short texts took 1.0 s. Add Streamlit, pandas,
Altair, a runtime index and a report in session state and **1.4–1.6 GB peak is the honest
estimate**. That is inside the 2.7 GB ceiling and well above the 690 MB floor, on as
little as 0.078 cores. First boot also downloads ~1.2 GB of gated weights.

**Conclusion: Plan A is viable but not comfortable.** It must be measured in the Cloud
logs on day one, not assumed.

### 2.4 The three plans

**Plan A — approved, build this.** Streamlit Community Cloud; CPU EmbeddingGemma;
precomputed CellGemma prediction exactly as today; Gemini free-tier synthesis; the
pipeline, prompt and validation unchanged.

**Plan B — conditional, only if A is throttled in practice.** Two candidates, to be
compared on retrieval quality *before* anything changes:

- **B1, Gemini embeddings.** `gemini-embedding-2` text input is listed as "Free of charge"
  on the Free Tier (<https://aistudio.google.com/docs/pricing.md>, read 2026-12-05), so the
  no-cost condition is met. It removes torch entirely, saving ~500 MB before weights. Two
  consequences that must be stated, not buried: the same page marks free-tier input as
  "Used to improve our products: **Yes**", so abstracts and the question would also reach
  Google's embedding endpoint, which is a change to `docs/data-privacy.md`; and index and
  query embeddings must come from the same model, so the comparison has to be done
  end to end.
- **B2, local BM25.** `rank_bm25` is pure Python and megabytes of memory. No model, no
  network, no new data leaving the machine, and it would make the hosted app trivially
  light. It is lexical, so it loses the contrary-probe trick that the current ranking
  depends on — that has to be measured, not asserted.

**How they get compared, before any switch.** Fixed evaluation on the existing corpus:
the four committed questions plus the suggested questions, each scored for (a) overlap of
the top-k with the current EmbeddingGemma ranking, (b) whether the known most-relevant
paper — the K562 CRISPRi single-cell screen — is retrieved and where it ranks, (c) whether
the contrary probes still surface anything, and (d) latency and peak RSS. The result is
written up before a line of the pipeline changes, and the switch needs your approval.

**Plan C — approved as the final fallback.** If the host cannot support retrieval at all:
the hosted app serves the historical example and clear local-install instructions, and
**offers no personal-key live generation**, because a personal key cannot fix a missing
retrieval path. The personal-key field is shown only when the host can actually complete a
report.

## 3. The literature index

**Nothing is committed.** Not the existing `data/index`, not abstracts, not embeddings, not
metadata — none of it ships in the repository. This keeps the redistribution position we
just closed in [`licensing.md`](licensing.md) closed, and it is why the design below
retrieves rather than bundles.

**Bounded runtime retrieval.** Each hosted report runs the existing four direction-neutral
Europe PMC queries live, at most 25 results each, keeps titles, abstracts and identifiers
in memory only, embeds and ranks them for that request, and discards everything when the
report is done. At ~100 abstracts a report this is a few megabytes and no persistence. The
retrieval, the ranking texts, the contrary probes and the quotation verification are the
code we already have and do not change.

- **Persistent index saving is disabled in hosted mode**, not merely defaulted off. The
  container disk is not persistent and the index handle is shared between visitors, so
  writing to it would be both a concurrency hazard and a provenance one.
- **On-demand abstract retrieval for selected publications** is the variant to investigate
  if the full four-query sweep proves too slow: run the queries for identifiers and
  titles, rank on those, then fetch abstracts only for the top k before the prompt is
  built. It would cut bytes but adds a round trip per report and weakens ranking, so it is
  an option to measure, not a default.
- If a prebuilt index is ever reconsidered, **redistribution permission must be
  established first**, per the inventory discipline in `licensing.md`: Europe PMC states
  that copyright holders retain reproduction and redistribution rights, so abstracts are
  not ours to ship, and embeddings derived from them need their own answer rather than an
  assumption.

## 4. Quota handling

### 4.1 Correcting the earlier reading — the endpoint matters

The snake_case codes `rate_limit_exceeded` and `quota_exceeded`
(<https://aistudio.google.com/docs/api-errors.md>) are documented for the **Interactions
API**. This project calls `models.generate_content` through `google-genai`, which uses
`generativelanguage.googleapis.com/v1beta/models/...:generateContent`. That endpoint
returns the **google.rpc envelope**, verified empirically on 2026-12-05 with
unauthenticated and invalid-key requests:

```json
{"error": {"code": 403, "message": "Permission denied on the service.",
           "status": "PERMISSION_DENIED",
           "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                        "reason": "ACCESS_DENIED", "domain": "googleapis.com",
                        "metadata": {"service": "generativelanguage.googleapis.com"}},
                       {"@type": "type.googleapis.com/google.rpc.LocalizedMessage", ...}]}}
```

So: a numeric `code`, a `status` string, and a `details` array of typed `google.rpc`
members. For exhaustion the documentation refers to `429 RESOURCE_EXHAUSTED`
(<https://aistudio.google.com/docs/troubleshooting.md>, read 2026-12-05).

**What is verified:** the envelope, the `status` strings, and that `ErrorInfo.reason`
is populated. **What is not verified:** that a real 429 from this endpoint carries
`google.rpc.QuotaFailure` or `google.rpc.RetryInfo`, and what its `quotaId` values look
like. The SDK does not parse them — `google-genai` 3.7.0 contains no reference to
`RESOURCE_EXHAUSTED`, `RetryInfo` or `QuotaFailure`; it exposes the raw body on
`APIError.details`, with `.code`, `.status` and `.message`.

**Verification step, before this ships:** capture one real 429 body of each kind from a
throwaway free-tier key, redact it, and commit it as a test fixture. The classifier is
built against recorded reality, not against a guess.

> **Step 1 outcome (2026-12-05).** The two real bodies above are committed under
> `tests/fixtures/gemini_errors/real/`. No real 429 was captured, because obtaining one
> would have meant deliberately exhausting the free-tier quota, which is ruled out. The
> 429 fixtures are therefore synthetic, kept in a separate `synthetic/` directory with a
> README stating which is which, and the residual uncertainty above stands: the per-day
> `quotaId` strings a real 429 carries are still unverified. The classifier does not
> depend on a particular string — it looks for a per-day marker in `QuotaFailure`,
> then `ErrorInfo`, then the message, and records which one decided in
> `ApiFailure.detail_source` — but a real body remains the thing that would confirm it.
> See [`step1-quota-classifier.md`](step1-quota-classifier.md).

### 4.2 Classification

```
classify(error) -> QuotaState(kind, retry_after, resets_at, source)
```

In order:

1. Not HTTP 429 → not a quota problem; existing error handling.
2. `details.error.details[]` contains `google.rpc.RetryInfo` → `kind=temporary`,
   `retry_after` = its `retryDelay`.
3. `details.error.details[]` contains `google.rpc.QuotaFailure` whose violation names a
   per-day quota (`quotaId` or `quotaMetric` matching a day dimension) → `kind=daily`.
4. `ErrorInfo.reason` matches a recorded per-day reason → `kind=daily`.
5. Otherwise, 429 with `status: RESOURCE_EXHAUSTED` and nothing conclusive →
   `kind=unknown`.

Rules that follow from your modifications:

- **The midnight-Pacific reset is displayed only for `kind=daily`**, where daily exhaustion
  is established from the structured details — never for `unknown`.
- **For `unknown`, no retry time is invented.** The copy says the shared key is
  unavailable and offers the other three doors.
- **No retries after confirmed daily exhaustion.** `quota_exceeded`/`kind=daily` fails
  immediately.
- **No nested retry loops.** *Corrected in Step 1 by measurement.* The Gemini
  documentation says the Python SDK retries transient errors up to four times, and this
  plan originally repeated that. Driving `google-genai` 3.7.0 through an
  `httpx2.MockTransport` shows it makes **one** outbound HTTP call per
  `generate_content` by default; `HttpRetryOptions(attempts=3)` produces 3 and
  `attempts=1` produces 1. So the retries do **not** compound today, and there was no
  nesting to undo. We still pass
  `HttpOptions(retry_options=HttpRetryOptions(attempts=1))` on the clients we build —
  defensive pinning, so a future SDK default cannot quietly multiply calls against the
  quota — and keep one retry policy, ours, next to the classification. Counts are
  asserted in `tests/test_llm_transport.py` rather than inferred.

### 4.3 What the user sees

| Kind | Headline | Body |
|---|---|---|
| `temporary` | "Busy right now — this is temporary" | "Try again in about N seconds" when `RetryInfo` gave N, else "in about a minute"; a retry button |
| `daily` | "Today's shared free-tier quota is used up" | Next reset as **00:00 Pacific**, with the equivalent local time when the browser's zone is known, plus: Google states that "specified rate limits are not guaranteed and actual capacity may vary" (<https://aistudio.google.com/docs/rate-limits.md>), so availability at the reset is **not** promised |
| `unknown` | "The shared key is unavailable right now" | No time, no speculation |

Reset times use `zoneinfo` with `America/Los_Angeles`, so DST is handled rather than
hardcoded as UTC−8; the local conversion degrades to "your local time could not be
determined" when the browser zone is unavailable. Daily quotas reset at midnight Pacific
and apply per project, not per key (same page).

In all three cases, and in every other failure, the panel always offers: a link to Google
AI Studio to create a personal key; the personal-key field **when the host can complete a
report** (Plans A and B, not Plan C); the GitHub repository with the local install; and the
historical example.

## 5. Security and cost

**Project.** A dedicated Gemini project used only for this app, free tier, **no Cloud
billing account linked**, no subscription, and no automatic paid fallback anywhere in the
code. Exhaustion is surfaced, never spent around. Note that per the troubleshooting page,
upgrading a project to the paid tier does not even unlock free-tier quota — there is no
quiet middle ground to drift into.

**Limits, all enforced in the app.**

| Control | Initial setting |
|---|---|
| Concurrent generations, process-wide | **1** |
| Process-wide generations per day | a fixed budget well under the free-tier allowance, reset on the same midnight-Pacific boundary |
| Per-session generations | a small cap, with a clear message and the other three doors when reached |
| Request length | a maximum question length, rejected before any API call |
| Administrator switches | a secret that disables shared-key generation instantly, leaving methods 2, 3 and 4 working; a second that disables all fresh generation (Step 4) |

The daily budget is ours and self-imposed; it is not a claim about Google's limits, which
are not published per model any more.

> Implemented in Step 4 ([`step4-limits-and-cache.md`](step4-limits-and-cache.md)); the shared-key daily pause became process-wide there. The hosting bundle, secrets wiring and hosted-mode enforcement are Step 5 ([`hosting.md`](hosting.md)), with measured memory and latency.

**What these counters are not.** Every limit in the table above is a process-wide counter
held in memory. Streamlit Community Cloud restarts, redeploys and sleeps the app, and each
restart resets all of them to zero: the daily budget is a courtesy brake on our own
traffic, not a financial safeguard, and nothing stops the day's effective total from
exceeding the budget across several restarts. The safeguard that actually holds is
structural and stated above — **the dedicated project has no Cloud billing account
linked**, so there is no payment instrument for an overrun to reach. That remains
mandatory for every stage of v0.1.1; if it were ever relaxed, these counters would not
substitute for it. A durable counter would need storage the free tier does not give us,
and is out of scope for v0.1.1.

**Gated model access.** EmbeddingGemma is a gated Hugging Face repository, so the hosted
app needs a read token to download it. The token is a deployment secret
(`HF_TOKEN` in Streamlit's secrets store, never committed, never in the image, never
logged), it is read once at model load and never placed in a report, export or provenance
block, and it is a read-only fine-grained token scoped to that repository so it cannot be
used for anything else. The redaction in `src/models/api_errors.py` already masks
`hf_…`-shaped strings, so a token echoed in an error message does not reach the user.
Under Plan C, where no model is loaded, no token is needed at all.

**Personal keys.**

- Held only in `st.session_state`, for that session.
- **Never** in `st.cache_resource` or any other cross-session cache. This is a real hazard
  in the current code: `app/resources.py` builds the provider with `@st.cache_resource`,
  which is process-wide. Personal-key providers are constructed per request and dropped.
- **Never** written to `os.environ`. `GeminiProvider` currently requires the key in the
  environment; it gains an explicit `api_key` argument so nothing global is touched.
- Never logged, never persisted, never in a report, an export, a provenance block or a
  cache key. Provenance records `key_source: "shared" | "personal"` — the fact, not the
  value. Rendered with `type="password"`.
- Tests assert the key value appears in no export, no log record and no cache key.
- Disclosed in plain words beside the field: **the key is transmitted to the server hosting
  this app**, used for that one request, held only for the session; and **the visitor is
  responsible for their own project's billing configuration and costs**, including whether
  their key is free-tier or paid, with a pointer to [`data-privacy.md`](data-privacy.md)
  for Google's data-use terms.

## 6. Report caching

> Implemented together with §5's limits in Step 4: [`step4-limits-and-cache.md`](step4-limits-and-cache.md).

**Initial scope: the predefined suggested questions only.** Cross-session caching is
restricted to the four non-sensitive questions already shipped in `app/content.py`. A
visitor's own free-text question is never cached and never served from another visitor's
cache. This removes at a stroke the risk of one person's phrasing leaking to another, and
it covers the traffic that actually repeats.

- **Key:** suggested-question id + retrieval settings + prompt version + prompt hash +
  prediction commit + model id. Any change busts it.
- **Shared key only.** Personal-key reports are never cached and never populate the cache.
- **Provenance preserved exactly.** The cached report keeps its original `generated_at`,
  model version, prompt version, latency, token usage, queries and validation counts. A
  cached report is labelled in the app and in **both exports**: "Served from cache.
  Generated <date, time, UTC>; not regenerated."
- **Storage:** in memory, bounded, with a TTL; nothing on disk, since the disk is not
  persistent. A restart empties it.
- Widening the cache beyond the suggested questions is a later decision, not part of this
  version.

## 7. Build order

1. **Quota classification** in `src/models/llm.py`: capture real 429 fixtures, add
   `QuotaState`, stop retrying confirmed daily exhaustion, disable the SDK's own retries,
   unit tests per kind.
2. **Access modes and the exhaustion panel** in `app/content.py`, `app/views.py`,
   `app/streamlit_app.py`, in the existing deep-blue identity.
3. **Personal-key plumbing**: `api_key` argument, session-scoped provider, masked field,
   disclosure copy, isolation tests.
4. **Guard rails**: concurrency of 1, daily budget, per-session cap, length limit, kill
   switch.
5. **Suggested-question cache** with provenance-preserving labels.
6. **Hosting bundle**: `requirements.txt` pin, secrets wiring, hosted-mode flag that
   disables index saving, `docs/hosting.md`, and a hosted section in `docs/data-privacy.md`
   covering what reaches our server as well as Google's.
7. **Deploy, then measure** RSS and latency from the Cloud logs, and decide A / B / C on
   that evidence rather than on this estimate.

Steps 1–5 are testable offline with the mock provider and change nothing about the science.

## 8. Risks and open questions

- **Memory.** 1.4–1.6 GB estimated against a 690 MB–2.7 GB envelope that may change without
  notice. This is the main reason Plan B exists.
- **Cold starts.** A sleeping app plus a 1.2 GB model download makes the first visit slow;
  the UI has to say so rather than appear broken.
- **Gated weights.** EmbeddingGemma requires accepting terms and authenticating. A hosted
  deployment needs an HF token in secrets, which is another credential to protect and to
  rotate, and its own terms question to check before deploying.
- **Abuse surface.** A public app holding our key invites scripted use; the guard rails
  above are the mitigation, and the kill switch is the backstop.
- **Unverified 429 shape.** Section 4.1 is explicit about what is assumed; the fixtures
  settle it before release.
- **Free-tier terms.** Content sent on a free key may be used to improve Google's products
  and may be read by human reviewers. Hosted visitors must be told this before they type,
  not in a footnote.

## 9. Out of scope

Prompt v3, the decoder investigation, TPU work, fine-tuning, OncoCell AI, additional
literature providers (Semantic Scholar is v0.2.0), any paid infrastructure, and any change
to the v0.1.0 release candidate.
