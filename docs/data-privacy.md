# Research data privacy

Generating a **live report** sends data to two third parties: Europe PMC and the Gemini
API. The offline historical example sends nothing anywhere.

## What leaves your machine

| Destination | What is sent | When |
|---|---|---|
| Europe PMC (`ebi.ac.uk`) | Four generated search queries: the perturbation target, cell line, knockdown terms and the predicted gene symbols. Your question text is **not** sent. | Each live report (always with runtime retrieval, the default; with an index on disk, unless "Search Europe PMC for new papers" is off) |
| Gemini API (Google) | **Your question, verbatim**; the experimental context (cell line, perturbation, dataset, notes); the 25 ranked signed gene tokens and their ranks; and the top-ranked retrieved abstracts (up to `k`, truncated to 3,000 characters each) | Once per report, when you press Generate |
| Hugging Face | A model download on first use of EmbeddingGemma, and your HF credentials for the gated repository | First run only |

Not sent anywhere: decoded expression values (excluded from the prompt since prompt
`research-report-v2`), the contents of your filesystem, and your API key — the key
authenticates the request and is never placed in the prompt or in a report.

Embedding runs **locally**. Abstracts are embedded on your machine; no text is sent to a
hosted embedding service.

## Do not submit

**Your question is sent verbatim to a third-party API.** Do not put any of the following
in it:

- patient data or anything identifying a person, including indirect identifiers;
- confidential or proprietary research data, internal protocols or collaborator material
  under embargo or NDA;
- unpublished findings, grant text, manuscript drafts or anything whose disclosure would
  compromise priority;
- credentials, internal URLs or infrastructure details.

Write questions about the public literature and the public prediction. If a question
cannot be asked without confidential content, do not ask it here.

## Gemini API data-use terms

Read from the **Gemini API Additional Terms of Service, effective 23 March 2026**
(<https://aistudio.google.com/docs/terms>) and the **Abuse monitoring** page
(<https://aistudio.google.com/docs/usage-policies>), which carries no date. Verify them
yourself before relying on them; terms change.

**Unpaid services** (AI Studio, and unpaid Gemini API quota — which is what a free API
key gives you):

- "Google uses the content you submit to the Services and any generated responses to
  provide, improve, and develop Google products and services and machine learning
  technologies".
- "human reviewers may read, annotate, and process your API input and output". Google
  states that it disconnects this data from the Google Account, API key and Cloud
  project first.
- The same terms say, of unpaid services: **"Do not submit sensitive, confidential, or
  personal information to the Unpaid Services."**

**Paid services** (used through an active Cloud Billing account):

- "Google doesn't use your prompts (including associated system instructions, cached
  content, and files such as images, videos, or documents) or responses to improve our
  products".
- Google "logs prompts and responses for a limited period of time, solely for detecting
  and preventing violations of the Prohibited Use Policy". No number is given in that
  sentence.

**Retention.** The abuse-monitoring page states that "Google retains the following data
for fifty-five (55) days" — prompts, contextual information and output — and 30 days for
Search and Maps grounding. That page does not say whether the 55 days applies to paid
use, and it is not reconciled with the paid tier's "limited period of time".

**Regional note.** The terms state that in the EEA, Switzerland and the UK the paid-tier
data-use terms apply to all services, including free ones. Separately, under *Use
Restrictions* (re-read 2026-12-11): "You may use only Paid Services when making API Clients
available to users in the European Economic Area, Switzerland, or the United Kingdom." The
shared key is free-tier, and the app cannot tell where a visitor is, so **the public v0.1.1
deployment offers no live reports at all**, with either key: personal keys are not assumed
to exempt the hosted app from this restriction. Live reports remain for private hosted
deployments, offered only to people for whom that use is permitted, and for local installs.

**Local installs.** When you run the app on your own computer with your own key, you are
the one using the Gemini API, under your own agreement with Google (the Gemini API
Additional Terms and the Google APIs Terms of Service, which apply alongside them).
**Neither the project's open-source licence nor the use of your own key exempts any use
from Google's terms**, including the regional restriction above, the age and
professional-use conditions, and the prohibition on clinical use. Whether unpaid (free
tier) use is appropriate for you depends on where you are, whether you make the app
available to anyone else, and what you send: read the terms for your own situation. If you
run the app for other people, you are operating an API client for them, with the
obligations that brings (for example a privacy notice, and requiring your users to comply
with the terms). The Google APIs Terms of Service also forbid using the APIs to transmit
protected health information without Google's written consent; the app is not for patient
data in any case.
The same terms say the Gemini API is for developers building "for professional or business
purposes, not for consumer use", that users must be 18 or older, and that it may not be used
in clinical practice or to give medical advice; the app's
[terms of use](../TERMS_OF_USE.md) restate these for its users.

### What this means in practice

If you are using a free API key, assume your question and the retrieved abstracts may be
used to improve Google's products and may be read by a human reviewer, and that Google's
own terms tell you not to send anything sensitive or confidential. A paid key removes
the product-improvement use but not the abuse logging.

## Europe PMC

Queries are generated from the public prediction, not from your question, so your
wording is not sent to Europe PMC. Requests identify themselves with a
`bioresearch-copilot/0.1` user agent and fetch at most 25 results per query through the
public REST API, which Europe PMC provides for automated access
(<https://europepmc.org/developers>).

## What this project stores

- Reports generated in the app live in your **browser session** only. Closing the tab
  discards them; nothing is written to disk unless you press a download button.
- `scripts/research_report.py` writes reports to `data/reports/`, which is git-ignored.
- Saving newly retrieved papers into `data/index` is **off by default** in the app and
  also git-ignored.
- **Local installs cache nothing.** The shared report cache below exists only on hosted
  deployments; on your own computer each report lives in your browser session (or in
  `data/reports/` from the command line) and nowhere else.
- **Cached reports are shared between visitors** on a hosted deployment, but only for the four predefined
  suggested questions asked with the default settings on the hosted shared key, and only
  when the report completed and passed validation. Your own questions, edited suggestions
  and anything generated with a personal key are never cached. The cache is in memory,
  holds at most 20 reports for 24 hours, and is emptied when the app restarts; a cached
  report says so on screen and in both downloads.
- No telemetry: `.streamlit/config.toml` sets `gatherUsageStats = false`.
- The server's own key is read from the environment or, on the hosted app, from
  Streamlit's secrets, and handed to the Gemini client only. No key — the server's or a
  personal one — appears in a report, an export, its provenance or a log.

## On the hosted app

What changes when the app runs on Streamlit Community Cloud ([hosting.md](hosting.md)):

- **What reaches our server.** Your question, the settings you choose and, in the personal
  mode, your key, all over HTTPS to the Streamlit server running the app. The server holds
  them in your session's memory while you use the app. It writes no report, question or
  key to disk; reports exist in your session and in the shared cache described above.
  Streamlit Community Cloud operates that server and its logs, under Streamlit's own
  terms; the app logs no question, report or key.
- **Europe PMC search is always on**, because the hosted app keeps no literature index:
  each report runs the four generated queries (not your question) and keeps the results
  in memory for that report only. Nothing is added to any stored index.
- **Hugging Face** sees the server, not you: the server downloads EmbeddingGemma once per
  start with the administrator's read-only token. Your text is embedded on the server and
  sent to no embedding service.
- **Gemini** receives what is listed at the top of this page, from the server, with the
  shared key (a free-tier project, whose terms are summarised above) or your own key.

## Personal API keys

The **Personal API key** mode asks for your own Gemini key, in a masked field. What
happens to it:

- **It is transmitted to the server hosting the app.** Your browser sends it to the
  Streamlit server, which sends it to Google with each report you generate. On a hosted
  copy that server is not your machine; on a local install it is.
- **It is held in that browser session's memory only**, in Streamlit's per-session state,
  wrapped so that printing or serialising the session cannot show it. It is not written to
  disk, to the environment, to a log, to any cache shared between sessions, or into a
  report, its provenance or an export. A report records only `key_source: "personal"` in
  its generation settings — the fact, not the key (hosted shared-key reports record
  `"shared"`, a local install `"local_environment"`).
- **Each report builds its own Gemini client** from the key and closes it when the request
  ends. Nothing made with your key is reused for another visitor or for the shared-key mode.
- **It is gone** when you press *Remove key*, when Google rejects it (the app removes a
  rejected key itself), or when the session ends.
- **Your own project's terms and billing apply.** Requests made with your key are governed
  by Google's Gemini API data-use terms for your key's project, summarised above — unpaid
  and paid use differ — and count against your project's quota and, if billing is enabled
  on it, its costs. You are responsible for that project's billing configuration.
- **No fallback.** If your key fails for any reason, the report fails; it is never retried
  with the shared key.
