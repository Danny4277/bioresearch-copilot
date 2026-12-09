# v0.1.1 Step 3 — personal API keys

> Merged as PR #13 at merge commit `0f01403` (2026-12-07), CI green on `main` with 241 tests.

Step 3 of [`hosting-plan-v0.1.1.md`](hosting-plan-v0.1.1.md) (§5, *Personal keys*). It makes
the **Personal API key** mode, shown as *coming soon* in
[Step 2](step2-access-modes.md), usable. It adds no usage limits or kill switch (Step 4),
no report caching (Step 5), no hosting bundle or deployment (Steps 6–7), no billing, no
embedding-model change and no new literature provider. Prompt `research-report-v2`, the
report schemas, scientific validation, the decoder caveats, the prediction artifacts and
the deep-blue identity are unchanged.

## What the visitor sees

[14 — before a key is entered](screenshots/14-personal-key.png) ·
[15 — with a key set](screenshots/15-personal-key-set.png)

1. **How to get a key** — a collapsed section with the three Google AI Studio steps and a
   link to <https://aistudio.google.com/apikey>.
2. **The disclosure, before the field**: the key is *transmitted to the server hosting this
   app* and sent from there to Google; it is held in the session's memory only, never
   logged, written to disk, cached across sessions or placed in a report, provenance or
   export; the question and abstracts go to Google under *Google's Gemini API data-use
   terms* for the key's project; and *the visitor is responsible for their own project's
   billing configuration and any costs*. Links to the terms and to
   [`data-privacy.md`](data-privacy.md), which gained a *Personal API keys* section.
3. **A masked field** (`type="password"`) in a form that clears itself on submit, with
   *Use this key for this session*. Obvious paste mistakes — empty, spaces or line breaks,
   non-ASCII, over 200 characters — are refused before anything is stored or sent, with a
   message that never echoes the input. Whether Google accepts the key is learnt from the
   first report.
4. **With a key set**: a confirmation, **Remove key**, and the usual question form.
   Generate is disabled until a key is set.

If the server cannot complete a report (no index, no SDK, no embedding model), the mode
shows what is missing and **no field at all** — the plan's rule that a personal key is
asked for only when the host can actually use it.

## How the key is held and used

| Requirement | How |
| --- | --- |
| Session-isolated | Stored in `st.session_state.personal_key`, per browser session, as an `access.PersonalKey`. Its `repr`/`str` show `PersonalKey(<hidden>)`; it refuses `pickle` and `deepcopy`; it compares by identity, never by value. The value is reachable only through `reveal()`. |
| Request-scoped provider | `resources.personal_provider(model, key)` builds a new `GeminiProvider` per Generate press. It is deliberately **not** `st.cache_resource` (process-wide, and its arguments would become a cache key). The provider is dropped when the request ends; a test finds no explicit-key provider alive afterwards. |
| Explicit `api_key`, no environment | `GeminiProvider(model, api_key=...)` hands the key to its own `genai.Client(api_key=...)`. It is not stored on the provider, not written to `os.environ`, and with an explicit key the environment's `GEMINI_API_KEY`/`GOOGLE_API_KEY` play no part — tested with a different key in the environment. `repr(provider)` shows only the model and `key_source`. |
| Remove key | **Remove key** sets the session's key to `None`, drops the personal quota pause (it belonged to that key's project) and gives the form a fresh, empty widget. A key Google rejects (`auth`) is removed the same way, automatically. |
| Independent quota state | Pauses are per quota scope (`access.scope_for`): `shared` for the live mode, `personal` for this one. Each visitor's pauses are in their own session. Exhausting the shared key never pauses a personal key and vice versa; entering a different key ends a personal pause. |
| No automatic fallback | A personal request uses the personal provider only; every failure is reported as that key's failure, and every personal notice says *The shared key was not used instead.* The failure panel in this mode does not offer the shared key. |
| Not in caches, logs, storage, provenance or exports | No `st.cache_*` sees the key. Reports record `generation.settings.key_source = "personal"` (or `"shared"`), the fact, never the value; the field already existed as a free dict, so the report schema is unchanged. Shared and personal reports have different request keys and are shown only in their own mode. |

The retry policy is unchanged and identical for both keys: established daily exhaustion,
authentication, permission and billing failures are never retried; a temporary limit is
retried within the existing bounds, with the visitor's own key only.

## Review checks before merge

| Check | How it holds |
| --- | --- |
| Personal clients closed after every request | `GeminiProvider.close()` closes a client the provider created (never an injected or shared one), is idempotent, and makes the provider unusable. `generate` closes the request's personal provider in a `finally`, so success, API failures, a rejected key, resource-loading failures, pipeline crashes and `st.rerun` all close it. The provider is held in a list local to that call, not in any module-level structure. |
| Removing a key clears everything | `forget_personal_key` sets the session's reference to `None`, deletes every key-field widget state (`personal_key_input_*`), drops the personal pause and gives the form a fresh widget. |
| Replacing a key | With a key set, *Use a different key* offers the same masked form. Accepting a new key forgets the old one and its pause first; the shared pause, if any, is untouched. |
| Unexpected SDK exceptions | `LLMError` is raised `from None`, so the SDK exception is not chained into tracebacks. Every message built from an exception is redacted, and in the personal mode the key's exact value is also scrubbed (`access.scrub`) — from on-page errors, the recorded failure and its `detail`, and the report's `generation.error` — so a key that is not `AIza…`-shaped is caught too. All exceptions are caught in `generate`, so none reaches Streamlit's traceback view. The scrub lives in the per-request `FailureRecorder`, not on the provider, which still holds no copy of the key. |
| Do-not-submit notice | Directly above the question box in both live modes: *Do not submit patient information, confidential research or unpublished sensitive data.* The personal-key disclosure says the same. |
| Local reports | `key_source` is `shared` only on the hosted app (`BIOCOPILOT_HOSTED=1`). A local install's live mode records `local_environment`, as does `scripts/research_report.py`; the personal mode records `personal`. |

Tests: 17 more in `tests/test_personal_key.py` (46 in all) — explicit close counted on five
request outcomes and on a resource failure, the shared client never closed, widget-state
removal, replacement with both pauses present, an SDK transport exception, a client
construction error and a pipeline crash each quoting a non-`AIza` key with every surface
searched (page, session state, logs including exception text, stdout/stderr, exports), no
exception chaining, the notice in both modes, and local labelling.

## A fix found on the way

With the theme's white `primaryColor`, Streamlit draws primary-button labels white as
well, so an **enabled** *Generate report* had white text on a white button. It was not
visible in earlier screenshots because Generate was always disabled there (no key). One
CSS rule in `app/styles.py` now gives enabled primary buttons the deep-blue page colour
as their label ink; nothing else in the identity changes.

## Tests

`tests/test_personal_key.py` (29), offline. Requests go through the real `google-genai`
client, the real `GeminiProvider` and the real `resources.personal_provider`; only the HTTP
transport is an `httpx2.MockTransport`, which records the `x-goog-api-key` of every request
and answers from the committed fixtures. Every socket connection is refused, and every key
is fabricated. Two `AppTest` instances stand for two visitors: separate session state,
shared `st.cache_resource`, as on a real server.

- **Credential isolation**: Alice's key is not in Bob's session; neither key appears in
  either session's state dump (widget values included), page or key field after submission.
- **Routing**: two personal visitors interleaved → `[A, B, A]`; a personal and a shared
  visitor → `[shared, A, shared]`; a key set in the session is not used by the live mode.
- **Quota-state isolation**: Alice's daily exhaustion pauses only Alice's personal scope —
  not Bob, not Alice's live mode; shared exhaustion does not pause a personal key.
- **No fallback**: daily, rate-limit, unknown, 503, billing, invalid-key and no-key fixtures
  each make zero shared-key requests and show the no-fallback sentence.
- **Invalid keys**: a rejected key is removed, says so, makes one request and creates no
  pause; malformed input is refused with nothing sent or stored and not echoed.
- **Clearing**: *Remove key* forgets the key and its pause, disables Generate and empties
  the field; a new key starts fresh.
- **Mode switching** keeps the key and keeps personal and shared reports apart.
- **Exports**: a personal report's JSON and Markdown exports, provenance, page, session
  state, DEBUG logs, stdout and stderr contain no key and no `AIza` string, and the report
  records `key_source: "personal"`.
- Units: `PersonalKey` hiding, pickling and copying; input checks; explicit key beats the
  environment and leaves it untouched; the personal provider is not a cached function.

`tests/test_access.py` was updated where it pinned Step 2's *unavailable* state. 241 tests
pass in total.

## Not in Step 3

Usage limits, concurrency and the kill switch (Step 4); the suggested-question cache
(Step 5); the hosting bundle and the hosted-mode index-saving switch (Step 6); deployment
(Step 7).
