# v0.1.1 Step 1 — the Gemini quota classifier and retry-policy correction

Step 1 of [`hosting-plan-v0.1.1.md`](hosting-plan-v0.1.1.md). It changes how a failed
Gemini call is *understood*. It adds no feature, no dependency and no hosted behaviour:
nothing is deployed, no billing account exists, and v0.1.0 (`7430af2`), prompt
`research-report-v2`, the report schemas, the validation rules, the scientific and decoder
caveats, the reference artifacts and the deep-blue identity are untouched.

## What was built

**`src/models/api_errors.py`** — classification of a `generate_content` failure from the
google.rpc envelope the endpoint actually returns (`code`, `status`,
`details[]` of typed `google.rpc` members), not the snake_case Interactions API schema.
`classify(exc)` returns a frozen `ApiFailure`:

| Field | Meaning |
| --- | --- |
| `kind` | `daily_quota`, `rate_limit`, `quota_unknown`, `auth`, `permission`, `billing`, `server`, `timeout`, `network`, `other` |
| `retryable` | whether a retry is allowed at all |
| `retry_after` | seconds the **server** asked for, from `RetryInfo`; `None` when it said nothing |
| `resets_at` | next midnight Pacific — set only for `daily_quota` |
| `reason`, `quota_id` | the `ErrorInfo.reason` and the violated quota, redacted and bounded |
| `detail_source` | which part of the envelope decided `kind` |

**Daily exhaustion is classified conservatively.** Structured detail decides first: a
`QuotaFailure` violation naming a per-day quota establishes it (and wins over a per-minute
violation listed alongside it), while violations that name only other quotas rule it out
whatever the message says. `ErrorInfo` is read the same way, but only metadata under
quota-named keys. The message alone establishes it only when it names a per-day request or
token quota ("requests per day", `GenerateRequestsPerDay…`) and mentions no other window.
Generic or ambiguous wording — "you exceeded your current quota, please check your plan
and billing details", "check quota", "daily limit reached", a message naming both a
per-day and a per-minute quota — stays `quota_unknown`. `detail_source` records which part
decided. `ApiFailure.shows_reset_time` is true only for `daily_quota` with a `resets_at`,
so **no other kind can ever display a reset**.

A **temporary rate limit** likewise needs evidence: a `RetryInfo` delay from the server, or
a named violated quota that is not a daily one. An `ErrorInfo.reason` of
`RATE_LIMIT_EXCEEDED` on its own decides nothing — it is sent with daily exhaustion too —
so it stays `quota_unknown`. `retry_after` is never synthesised, and confirmed daily
exhaustion carries none even when the server sends a `RetryInfo`.
`NEVER_RETRY = {daily_quota, auth, permission, billing}`.

`classify` never raises — every path is wrapped, and a hostile exception degrades to
`kind="other"` rather than failing the request a second time.

**`src/models/llm.py`** — `GeminiProvider.generate_json` now classifies before deciding,
instead of comparing the status code against a set. It retries only when
`failure.retryable` and `failure.kind not in NEVER_RETRY`, waits `retry_after` when the
server named one (bounded by `max_retry_delay`, default 30 s) and its own exponential
backoff otherwise, and raises `LLMError` carrying `failure=` so the caller can tell daily
exhaustion from a rate limit without parsing prose. `provider.last_failure` holds the last
classification for the UI. `_client_kwargs()` pins `HttpRetryOptions(attempts=1)` on
clients we construct, and returns `{}` on an SDK without it so older versions still work.

The existing local and CLI behaviour is preserved: the constructor signature is unchanged
apart from two keyword arguments with defaults, the error message still begins
`Gemini API error <status>: …`, and every pre-existing test in `tests/test_llm.py` passes
unmodified. What changes locally is that upstream text no longer follows that prefix; the
next sections say where it went.

## The correction: there was no nested retry loop

The plan said the SDK retries transient errors itself (5 attempts) and compounds with our
three. That came from the documentation. Measured against an `httpx2.MockTransport`,
`google-genai` 3.7.0 makes **one** outbound HTTP call per `generate_content` by default —
`HttpRetryOptions(attempts=3)` gives 3, `attempts=1` gives 1. Nothing was compounding.
`attempts=1` stays as defensive pinning against a future default, not as a fix, and
`docs/hosting-plan-v0.1.1.md` §4.2 now says so.

## Messages are allowlisted, not just redacted

`ApiFailure.message` — and so `str(LLMError)` — is assembled only from fixed text: one
headline per kind, a few status-specific lines for `other` (400 invalid request, 404 model
not found with a pointer to `BIOCOPILOT_LLM_MODEL`, 413 too large), the HTTP status, and an
`ErrorInfo.reason` only when it is in `KNOWN_REASONS`. **No upstream text reaches it,
redacted or otherwise.** That matters because `src/pipelines/research_pipeline.py` writes
`str(LLMError)` into the report's generation record, which reaches the provenance block
and both exports; an allowlist is the property the hosted app needs, where a redaction
pattern can only ever be a best effort.

The upstream message is kept in `ApiFailure.detail`: credential shapes (`AIza…`, `hf_…`,
`sk-…`, `ya29.…`, `Bearer …`, `?key=…`, `key: …`) and email addresses masked, bounded to
200 characters, excluded from `repr` and equality. Nothing in the app, the pipeline or the
exports renders it. The one way to see it is deliberate and local:
`scripts/research_report.py --show-error-detail` prints it to stderr, which preserves the
debugging the CLI used to offer without writing it to the report.

Also redacted: the app's two backstop `st.error` messages for unexpected exceptions, and
the SDK-side "returned no text" message. The project has no logging calls; the leak test
captures log records at DEBUG anyway, so one added later is covered.

## Fixtures

`tests/fixtures/gemini_errors/` with `real/` and `synthetic/` kept apart and a README
stating which is which.

- **`real/`** — two bodies captured from the live endpoint on 2026-12-05: a 403
  `PERMISSION_DENIED` / `ACCESS_DENIED` (no key) and a 400 `INVALID_ARGUMENT` /
  `API_KEY_INVALID` (obviously fake key). Neither request carried a working credential, so
  neither consumed quota. Neither body contained anything needing redaction.
- **`synthetic/`** — the 429 variants, `503` and `402`, hand-written from the documented
  `QuotaFailure` / `RetryInfo` / `ErrorInfo` structures plus the degenerate cases.

**No fixture was obtained by exhausting the free-tier quota.** That is why there is no real
429, and why the plan's residual uncertainty about real per-day `quotaId` strings still
stands rather than being quietly closed.

One thing the real 400 fixture settles: an invalid key comes back as **400
`INVALID_ARGUMENT`**, not 401. Classifying on the status code alone would have called it a
generic client error; `ErrorInfo.reason` is what makes it `auth`, and therefore never
retried.

## Tests

142 pass locally and in CI, where `tests/test_llm_transport.py` now runs too.

`tests/test_api_errors.py` (57): the fixtures, both rules, redaction, `parse_duration`,
`next_pacific_midnight` in both DST directions and from a UTC instant; the degenerate
shapes — no `details`, `details` as a string or wrapped in a list, `violations` that is not
a list, an unparseable `retryDelay`, an unrecognised `@type`, `RESOURCE_EXHAUSTED` with no
numeric code, an exception whose attributes raise; the conservative cases above, one test
each; and an allowlist check that every fixture's message is built only from fixed text and
known reasons.

`tests/test_llm_transport.py` (12): outbound HTTP requests **counted** through a mocked
transport — 1 for confirmed daily exhaustion, invalid credentials, permission denied and
billing however high `max_retries` goes; `max_retries + 1` for a 503; 2 with a 30 s wait
for a 429 whose `RetryInfo` said 39 s; 2 with our own 2 s backoff for a bare 429; 1 for a
success. An autouse guard refuses every socket connection and removes `GEMINI_API_KEY` and
`GOOGLE_API_KEY`, so a test that reached the network or needed a real key would fail; one
test proves the guard is active. **CI installs `[dev,app,llm]` and sets
`BIOCOPILOT_REQUIRE_LLM_TESTS=1`, so a missing SDK there is a failure, not a skip.**

`tests/test_error_leaks.py` (4): a Gemini error whose message, `ErrorInfo` metadata,
`QuotaFailure` violations and exception text are full of canaries — a key, a bearer token,
a project number, an email address, a unique upstream phrase — runs through the whole
pipeline for daily, unknown and auth failures. The report object, JSON export, Markdown
export, provenance block, generation record, DEBUG log records, stdout and stderr are
searched; no canary appears in any of them.

## Not in Step 1

The UI panel, the four access methods, the personal-key field, the usage counters and the
kill switch are Step 2 and later. `app/resources.py` still builds the provider with
`@st.cache_resource`; that is the personal-key hazard recorded in the plan and it is
addressed when personal keys are introduced, not here.
