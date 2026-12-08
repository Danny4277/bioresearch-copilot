# v0.1.1 Step 4 — usage limits and report caching

Guard rails for hosting the app on one shared free-tier key, and a small cross-session
cache for the predefined suggested questions. This covers §5 *Limits* and §6 *Report
caching* of [`hosting-plan-v0.1.1.md`](hosting-plan-v0.1.1.md); the cache, listed there as
a separate step, was brought into this step at review. No deployment, billing, embedding
change or new literature provider. Prompt `research-report-v2`, the report schema,
scientific validation, decoder caveats, reference artifacts and the deep-blue identity are
unchanged.

All of it lives in `app/limits.py` (no Streamlit import, injected clocks) and one
process-wide object, `resources.hosting()`.

## The financial safeguard is not these counters

**Every counter, the shared-key pause and the cache are held in memory and reset when the
hosting process restarts, redeploys or sleeps.** A day's real total of shared-key requests
can therefore exceed the configured budget across restarts. These limits are a courtesy
brake on our own traffic and a fairness rule between visitors — not a financial control.

**The primary financial safeguard remains a dedicated free-tier Gemini project with no
linked billing account.** With no payment instrument attached, an overrun has nothing to
charge. That is mandatory for every deployment of v0.1.1, and nothing in this step
substitutes for it.

## Limits

| Limit | Initial value | Setting | Scope |
| --- | --- | --- | --- |
| Fresh report generations running at once | **1** | `BIOCOPILOT_MAX_CONCURRENT_GENERATIONS` (1–8) | process, both key types |
| Shared-key Gemini requests per Pacific day, **retries included** | **100** | `BIOCOPILOT_SHARED_DAILY_REQUESTS` | process, shared key only |
| Fresh shared-key reports per browser session | **3** | `BIOCOPILOT_SESSION_SHARED_REPORTS` | session, shared key only |
| Question length | **2,000** characters | `BIOCOPILOT_MAX_QUESTION_CHARS` | every request |
| Output tokens | **8,192** | `BIOCOPILOT_MAX_OUTPUT_TOKENS` (4,096–32,768) | every request |
| Kill switch | off | `BIOCOPILOT_KILL_SWITCH=1`, in the environment or Streamlit secrets | shared key only |
| Cached reports | **20**, **24 h** TTL | `BIOCOPILOT_CACHE_MAX_REPORTS`, `BIOCOPILOT_CACHE_TTL_HOURS` | process |

An unparsable or out-of-range setting falls back to the default, never to something looser.
The daily budget of 100 is our own figure, chosen to be well under the free tier; it is not
a statement of Google's limits.

**How each holds.**

- **Concurrency** — `GenerationGate`, a lock-guarded counter taken without blocking. A
  visitor who presses Generate while another report is running is told so at once and
  nothing is sent. The slot is taken in a `with` block and released however it exits:
  success, Gemini failure, a pipeline exception, a hosting limit, or `st.rerun`. Cached
  reports take no slot.
- **Daily budget** — `DailyBudget.reserve()` is atomic, so concurrent visitors cannot
  together exceed it. It is charged by a guard the provider calls **before every outbound
  attempt**, so a request that is retried three times costs four. If the budget runs out
  between retries, the next attempt is not sent and the report says the app's budget
  stopped it. The counter restarts at midnight Pacific (DST-aware).
- **Shared-key daily pause** — since this step it is **process-wide**: once one visitor's
  request establishes daily exhaustion of the shared project, every session's shared
  Generate is paused until the scheduled Pacific reset, checked against the clock on every
  run. Only established daily exhaustion sets it; a later report never shortens it. A
  personal key's pause stays per session (Step 3).
- **Per-session allowance** — counted when a fresh shared-key generation starts. Cached
  reports and personal-key reports do not count. Opening a new session resets it, which is
  why it is a fairness rule and not a budget.
- **Question length** — the browser stops typing at the limit, and the server rejects a
  longer question before any cache lookup, slot, budget or API call.
- **Output tokens** — bounded to 4,096–32,768. A response that stops at the limit
  (`finish_reason = MAX_TOKENS`) is **never** accepted or repaired, even if it happens to
  parse: the report is marked `invalid_output` with "output stopped at the
  max_output_tokens limit (N); the report is incomplete and was not used", and it is not
  retried, because the same limit would cut it off again.
- **Kill switch** — read on every run and before every shared-key attempt, so turning it on
  stops new requests and the next retry of one in flight. The example, cached reports,
  personal keys and local installs keep working.

## What visitors see

Hosting-limit notices and Gemini-quota notices are worded apart. Every refusal by this
app's own limits ends with *This is a limit set by this app to share its free capacity,
not a Gemini quota.* Gemini notices (Step 2) never say that.

| Situation | Headline |
| --- | --- |
| Another report running | *Another report is being generated right now* |
| App budget spent | *This app's daily budget for the shared key is used up* — with the app's own midnight-Pacific restart, and a note that the counter also restarts with the app |
| Session allowance spent | *You have used this session's 3 shared-key reports* |
| Kill switch | *Live reports with the shared key are switched off* |
| Question too long | *Questions are limited to 2,000 characters* |
| Shared project out of daily quota | *Today's shared free-tier Gemini quota is used up* (Gemini's, Step 2 wording) |

[16 — the kill switch on the hosted app](screenshots/16-kill-switch.png) (captured with the mock provider; no Gemini request).

While shared generation is unavailable for any of these reasons, the page lists **cached
reports you can still open**, which send nothing. With `BIOCOPILOT_HOSTED=1` the sidebar
shows how many of the day's shared-key requests remain.

## Report cache

- **Eligible:** only the four predefined suggested questions, exactly as shipped (an edited
  suggestion is the visitor's own question), with the approved settings — 12 abstracts,
  Europe PMC search on, index saving off — on the hosted shared key. Personal-key reports,
  local-install reports and every free-text question are excluded, by the caller and again
  by `ReportCache.put`, which accepts only `key_source == "shared"`.
- **Only complete reports:** `status == "complete"`, i.e. structured output that passed
  validation. `invalid_output`, `llm_error` and `insufficient_evidence` are never cached.
- **Identity** (`CacheIdentity`, hashed): suggested-question id; prediction version (model,
  decoding, source commit and the sha256 of every prediction file); prompt version and a
  hash of the system prompt and the prompt-building code; retrieval configuration (k,
  search on/off, results per query, genes per group, minimum evidence, abstract length);
  embedding model; literature-index version (hash of its `meta.json`); Gemini model; and
  generation settings (temperature, output-token limit, attempts). Changing any of them is
  a miss.
- **Bounded:** 20 reports, least recently used evicted first, 24-hour TTL, in memory only.
- **Preserved exactly:** the cached report is stored and served as a deep copy of the
  generated one — original `created_at`, provenance, generation record, citations,
  verified excerpts and validation results unchanged.
- **Labelled** in the app (an info banner above the report) and in **both exports**: the
  Markdown starts with *Served from cache. Generated <date> (UTC); not regenerated.*, and
  the JSON gains a top-level `served_from_cache` object (label, generation time, cache time,
  identity hash). The report object itself, and every non-cached export, is unchanged.
- **One request for simultaneous askers:** after taking the generation slot the cache is
  checked again, so a visitor who pressed the same suggestion while it was being generated
  receives that report instead of a second request.

## Tests

`tests/test_limits.py` (41, units with injected clocks) and `tests/test_hosting_app.py`
(26, the real app with several `AppTest` visitors in one process, over the real
`google-genai` client and a recording mock transport; sockets refused; fabricated keys).

- **Simultaneous visitors and races:** 48 threads through the gate never exceed one;
  64 threads reserving a budget of 10 get exactly 10; 40 threads through the app's own
  guard against a budget of 5 get exactly 5; concurrent cache puts and gets keep the bound;
  a second visitor (live or personal) gets the busy notice with nothing sent.
- **Budget accounting during retries:** four outbound attempts charge four; a budget of 2
  stops a retried request after two; a budget of 3 in the app shows exactly three requests,
  then the app-budget notice for every visitor, while a personal key still works.
- **Daily resets:** budget and pause end exactly at midnight Pacific, including across the
  spring-forward DST change; the shared pause applies to every session and ends at its reset.
- **Process restarts:** a new `Hosting` (and, in the app, clearing `resources.hosting`)
  starts every counter, the pause and the cache from zero.
- **Cache expiration and invalidation:** 24 h TTL; LRU bound; each identity field changes
  the key; a changed Gemini model or literature index is a miss in the app.
- **Credential isolation:** a personal-key report for a suggested question is not cached
  and the next shared visitor makes a shared-key request; no personal key appears in the
  other session.
- **Failure cleanup:** the slot is free after success, a 503, Gemini daily exhaustion, a
  pipeline crash, the budget running out mid-request and the kill switch turning on
  mid-request.
- Session allowance (cached reports free, personal keys not counted), question length (UI
  limit and the server check with the UI limit removed), kill switch scope, output cut off
  at the token limit, labels in the UI and both exports, configuration bounds.

Existing tests that pinned Step 2's per-session shared pause now read the process-wide one.
308 tests pass.
