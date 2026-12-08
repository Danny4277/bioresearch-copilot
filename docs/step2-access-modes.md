# v0.1.1 Step 2 — access modes and the quota-exhaustion experience

> **Since Step 3** the personal-key mode is available; see
> [`step3-personal-keys.md`](step3-personal-keys.md). This page records Step 2 as merged;
> screenshot 07 shows the Step 2 state, and 09–13 were re-captured with Step 3's
> alternatives.

Step 2 of [`hosting-plan-v0.1.1.md`](hosting-plan-v0.1.1.md), built on the Step 1
classifier ([`step1-quota-classifier.md`](step1-quota-classifier.md)). It is interface only.
There is no personal-key plumbing, no shared report caching, no usage counter, no
deployment, no billing and no new literature provider. Prompt `research-report-v2`, the
report schemas, the validation rules, the scientific and decoder caveats, the reference
artifacts and the deep-blue identity are unchanged, and a local install behaves as before
apart from the two new modes in the sidebar.

## The four access modes

The sidebar's **Mode** control now has four entries, with deep links
`?mode=example|live|personal|local` (an unknown value falls back to the example):

| Mode | Status | What it shows |
| --- | --- | --- |
| Historical example (offline) | unchanged | the 2026-12-05 report, no key, no network |
| Live report | unchanged pipeline | your question, using the key configured on the server |
| Personal API key (coming soon) | **unavailable** | what is coming, its disclosure, and the other ways in |
| Install locally | new | the GitHub quickstart commands, the AI Studio link, the full quickstart link |

**Personal API key** is shown so visitors can see it exists and what to do meanwhile. It has
**no input field of any kind** — a test asserts the page has no text input — and says so in
plain words. It already carries the disclosure Step 3 will need: a key entered there will
be transmitted to the server hosting the app, and the visitor's own Google project's
billing configuration will apply.

The personal-key and install modes put their panel directly under the header instead of
below the onboarding, so the page visibly changes when one is picked.

**`BIOCOPILOT_HOSTED=1`** changes wording only: the live mode is labelled *Live report
(shared free-tier key)*, its onboarding card says the visitor needs nothing and that shared
capacity can run out, and authentication failures blame the app's setup rather than the
visitor's environment. Without it, every label and message describes a local install, as
before. Step 6 of the plan will extend this flag (disabling index saving in hosted mode);
nothing does so yet.

## What a failed live report shows

`app/access.py` turns the Step 1 `ApiFailure` into a `Notice`, from fixed text and parsed
numbers only — it never reads `ApiFailure.detail`. `views.failure_panel` renders it above
the report tabs, in the existing warning/error styles.

| Failure | Headline | Time shown |
| --- | --- | --- |
| Daily exhaustion, established | *Today's shared free-tier Gemini quota is used up* (hosted) | next midnight Pacific with its UTC equivalent, and the visitor's local time when the browser reports a zone |
| Temporary rate limit | *Gemini is busy right now — this limit is temporary* | the server's `RetryInfo` delay, or the statement that Gemini gave none |
| Unknown quota error | *Gemini returned a quota error that could not be identified* | **none** |
| Authentication | *The Gemini API key was rejected* | none |
| Permission, billing, server, timeout, network | a fixed title per kind | none |

- **The reset appears only for established daily exhaustion.** It comes from
  `ApiFailure.shows_reset_time`, and a test runs every other kind with a `resets_at`
  deliberately set to prove none of them renders it.
- **The local time** uses `st.context.timezone`. When the browser gives none, or an
  unknown zone, the panel says the local time could not be determined and shows Pacific
  and UTC only.
- **Capacity at the reset is not promised.** The daily panel cites Google's statement
  that specified rate limits are not guaranteed and actual capacity may vary, with a link
  to the [rate-limits page](https://ai.google.dev/gemini-api/docs/rate-limits).
- **A retry time is never invented.** A rate limit without `RetryInfo` says Gemini gave no
  delay; an unknown quota error shows no number at all (tested by asserting the notice
  contains no digit). *Not the daily quota* is claimed only when the violated quota was
  named and is not a daily one.
- **After established daily exhaustion, Generate is paused for that browser session**
  until the reset, so a visitor cannot send requests that are certain to fail. This is a
  session-scoped convenience, not a usage limit: the process-wide budget, concurrency
  limit and kill switch are Step 4. The pause:
  - is created only by `access.pause_for`, which returns one only for established daily
    exhaustion with a computed reset — rate limits, unknown quota errors and every other
    failure never pause;
  - belongs to the **quota scope** of the mode that failed (`access.scope_for`: the live
    mode draws on the `shared` scope; the example, personal and install modes have none),
    so it disables only that mode's Generate and suggestion buttons;
  - lasts until exactly the scheduled midnight-Pacific reset, and is re-evaluated by
    `access.active_pause` on every script run, which drops it once the reset has passed;
  - is neither cleared nor extended by switching modes or clearing the report list; a reset
    that passes while the visitor is in another mode ends it on their return;
  - leaves the failed report, its tabs and both downloads, the historical example and the
    install instructions available.

Every panel ends with the same **other ways to continue**: create a key in
[Google AI Studio](https://aistudio.google.com/apikey); *use your own key in this app —
coming in a later update*; the [GitHub quickstart](https://github.com/Danny4277/bioresearch-copilot#quickstart);
and a button that opens the historical example.

The failure is captured per request by `access.FailureRecorder`, a thin wrapper around the
provider. The provider itself is a process-wide `st.cache_resource` object, so reading a
failure off it would race with other visitors; the wrapper is created per Generate press
and belongs to that session alone.

## Screenshots

1440 × 1620, captured 2026-12-06 with `BIOCOPILOT_HOSTED=1` and no API key:

- [07 — Personal API key, unavailable](screenshots/07-personal-key-unavailable.png)
- [08 — Install locally](screenshots/08-install-locally.png)
- [13 — Hosted overview with the four mode cards](screenshots/13-hosted-overview.png)

### Simulated error states

The four failure panels below are **simulated error states**, not captures of failed live
requests. No Gemini request was made for them and no quota was used. They come from
`scripts/preview_failure_states.py`, which renders the real `views.failure_panel` from a
real classification of each committed fixture, with "now" fixed at 2026-12-06 15:30 PST and
the visitor in Europe/London. Each image says *Simulated error state* at the top and names
its fixture, and each file name carries `simulated`. Three of the fixtures are synthetic
(hand-written from documented structures); the authentication one is a real response
captured without a working key. In the app these panels appear after a failed Generate
press.

- [09 — Daily exhaustion (simulated)](screenshots/09-simulated-daily-quota.png), synthetic fixture
- [10 — Temporary rate limit (simulated)](screenshots/10-simulated-rate-limit.png), synthetic fixture
- [11 — Unknown quota error (simulated)](screenshots/11-simulated-unknown-quota.png), synthetic fixture
- [12 — Authentication failure (simulated)](screenshots/12-simulated-auth-failure.png), real fixture

## Tests

`tests/test_access.py` (52). The notice rules on pure functions — every kind, hosted and
local wording, the browser-zone fallbacks, the no-digit check for unknown errors, the
reset-only-for-daily sweep, and that canary text in `ApiFailure.detail` never reaches a
notice. Then the real Streamlit script under `AppTest`, with a `GeminiProvider` whose fake
client raises the committed fixtures: the personal mode has no text input; the install mode
shows the quickstart; the example button switches mode; daily exhaustion shows the reset,
makes exactly one request, pauses Generate and the suggestion buttons, survives a rerun
without duplicating the panel, and un-pauses once the reset has passed; a rate limit shows
39 seconds and does not pause; an unknown quota error shows no time; authentication
failures differ hosted and local; and no canary from a leaky error body appears anywhere on
the page. The pause has its own tests: only established daily exhaustion creates one (every
other fixture is swept); it covers only the live mode's scope; it ends exactly at the
Pacific midnight reset and is dropped on the next run after it; temporary and unknown
quota errors leave Generate enabled; mode switches and clearing the report list neither
clear nor extend it; and while paused, the failed report with both downloads, the example
and the install instructions stay available without another Gemini call.

194 tests pass in total, with the mocked-transport tests required in CI.

## Not in Step 2

Personal-key plumbing (Step 3), usage limits and the kill switch (Step 4), the
suggested-question cache (Step 5), the hosting bundle (Step 6) and deployment (Step 7).
