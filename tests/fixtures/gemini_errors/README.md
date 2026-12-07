# Gemini `generateContent` error fixtures

Response bodies used by `tests/test_api_errors.py` to pin
`src/models/api_errors.classify`. Every file is the `{"error": {...}}` body as
`generativelanguage.googleapis.com` returns it — the google.rpc envelope, **not** the
snake_case `rate_limit_exceeded` / `quota_exceeded` schema documented for the Interactions
API (see `docs/hosting-plan-v0.1.1.md` §4.1).

The two directories are not interchangeable, and tests say which one they read.

## `real/` — captured from the live endpoint

Captured on 2026-12-05 against
`POST /v1beta/models/gemini-3.8-flash:generateContent`, reformatted with
`json.dumps(..., indent=2)` and otherwise unmodified. Neither request carried a working
credential, so neither consumed quota:

| File | How it was produced |
| --- | --- |
| `403-permission-denied-no-key.json` | request with no API key at all |
| `400-api-key-invalid.json` | request with the obviously fake key `AIzaNOTAREALKEY0000…` |

Nothing in them needed redaction: the bodies contain no key, token, project number or
account identifier. Had they contained one it would have been replaced with `[redacted]`
and noted here.

**No fixture was obtained by exhausting the free-tier quota**, deliberately or otherwise,
which is why there is no real 429 here. If a 429 is ever observed in ordinary use, its
body belongs in this directory, redacted, with the synthetic counterpart retired.

## `synthetic/` — hand-written from documented structures

These are **written by us**, not captured. They encode the shapes documented for
`google.rpc.QuotaFailure`, `google.rpc.RetryInfo` and `google.rpc.ErrorInfo` plus the
degenerate cases a classifier has to survive. Field values (quota IDs, limits, delays) are
plausible rather than observed, so a test must never treat them as evidence of what the
free tier's actual limits are.

| File | What it exercises |
| --- | --- |
| `429-daily-quota-failure.json` | `QuotaFailure` whose `quotaId` marks a per-day quota → established daily exhaustion |
| `429-per-minute-with-retry-info.json` | per-minute `quotaId` plus `RetryInfo: 39s` → temporary rate limit with a stated delay |
| `429-bare.json` | 429 with no `details` at all → unknown quota error, no retry time claimed |
| `429-malformed-details.json` | a string in `details`, `violations` that is not a list, an unparseable `retryDelay`, an unrecognised `@type` |
| `429-leaky-message.json` | a message carrying an `AIza…` key and a `ya29.…` bearer token, to prove redaction |
| `503-unavailable.json` | server failure → retryable |
| `402-billing.json` | `BILLING_DISABLED` → never retried |

The credential-shaped strings in `429-leaky-message.json` are fabricated and have never
been valid.
