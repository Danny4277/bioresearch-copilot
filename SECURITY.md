# Security policy

## Reporting a vulnerability

**Please do not open a public issue for a security problem.** Report it privately through
GitHub: on the repository's **Security** tab, choose **Report a vulnerability**. Only the
maintainer sees the report.

Include what you found, how to reproduce it, the version or commit, and what an attacker
could do with it. **Never include a real API key or token**, yours or anyone else's: if a
report needs one, describe it instead.

This is a research project maintained in spare time, with no bug bounty. You can expect an
acknowledgement within 7 days and an assessment within 30 days. Fixes are released as soon
as they are ready, and credited to you in the changelog unless you prefer otherwise.

If you find that a credential has been exposed — committed to the repository, printed by
the app, or written into a report or log — report it the same way and, if the credential is
yours, revoke it at once in Google AI Studio or your Hugging Face settings.

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.x (latest) | yes |
| earlier | no |

Security fixes go into the latest release only.

## What is in scope

The project's own code and documentation, in particular anything that could:

- expose a Gemini API key or Hugging Face token: in the interface, a log, an error
  message, a report, an export, the report cache or the repository;
- let one user of a hosted deployment see another user's key, question or report, or make
  requests with someone else's key;
- get around the hosted limits, the terms-of-use step or the generation switches;
- make the app send data somewhere other than Europe PMC, Hugging Face and the Gemini API,
  or send more than [data-privacy.md](docs/data-privacy.md) says;
- get content past report validation, for example a citation to a paper that was not
  retrieved, or a quotation that is not in its abstract.

Out of scope: vulnerabilities in Streamlit, PyTorch, the Gemini API, Hugging Face, Europe PMC
or other dependencies (report them to their maintainers; tell us if this project needs to
respond), denial of service against a deployment through ordinary use, and model outputs
that are wrong but pass validation (open a normal issue: that is a scientific limitation,
see [limitations.md](docs/limitations.md)).

## How credentials are handled

- No key or token is committed, and none ever has been; the history has been checked.
  Google's API terms forbid embedding developer credentials in open-source projects, and
  this repository never will.
- Keys are read from the environment or the git-ignored `.streamlit/secrets.toml`, or pasted
  into Personal API key mode, where they are held in that browser session's memory only.
  They are passed to the Gemini client and nowhere else: never displayed, logged, cached,
  stored or placed in a report, its provenance or an export. Error messages are scrubbed of
  configured credentials before display.
- `python scripts/doctor.py` reports where a credential was found, never its value, and
  fails if `.streamlit/secrets.toml` is not git-ignored.
- Tests use fabricated keys and refuse real network connections.
