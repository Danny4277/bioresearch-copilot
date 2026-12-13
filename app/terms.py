"""Terms of use for hosted deployments (v0.1.1 compliance).

On a hosted deployment, public or private, a browser session must accept
``TERMS_OF_USE.md`` before its first live report: the Gemma Terms of Use treat a hosted
service as a distribution of EmbeddingGemma and require its use restrictions to be part of
the terms governing the app. A local install is not gated: its user runs the app and the
models under the third-party terms directly.

Acceptance is held in the browser session only, against ``VERSION``; a new version asks
again. It is checked on the server before anything else in a generation, whatever the
widgets say.
"""

from __future__ import annotations

from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

#: The version date at the top of TERMS_OF_USE.md. Change both together.
VERSION = "2026-12-12.1"
PATH = Path(__file__).resolve().parents[1] / "TERMS_OF_USE.md"
STATE_KEY = "terms_accepted_version"
WIDGET_KEY = "terms_box"

CHECKBOX_LABEL = (
    "I am 18 or older, I am using this app for professional or academic research, and I "
    "accept the Terms of Use, including the Gemma use restrictions."
)

SUMMARY = (
    "**Before your first live report.** This hosted app is an early-access research "
    "preview for professional or academic research by adults aged 18 or over. It is not "
    "for clinical use or medical advice. Do not submit personal, patient, confidential, "
    "unpublished or other sensitive information: your question is sent to Google's Gemini "
    "API, and on the app's free-tier key Google may use it to improve its products and "
    "human reviewers may read it. The app runs EmbeddingGemma, so the Gemma Terms of Use "
    "and its Prohibited Use Policy apply to how you use it and its outputs."
)

NOT_ACCEPTED = "Accept the Terms of Use above before generating a report. Nothing was sent."


def required(hosted: bool) -> bool:
    """Only hosted deployments ask for acceptance."""
    return hosted


def accepted(state: MutableMapping[str, Any]) -> bool:
    return state.get(STATE_KEY) == VERSION


def record(state: MutableMapping[str, Any], ticked: bool) -> None:
    """Keep the session's answer in a plain key, so it survives the widget being hidden."""
    if ticked:
        state[STATE_KEY] = VERSION
    else:
        state.pop(STATE_KEY, None)


def may_generate(state: MutableMapping[str, Any], hosted: bool) -> bool:
    return accepted(state) or not required(hosted)


def text() -> str:
    """The full terms, read from the repository (part of the hosted bundle)."""
    return PATH.read_text(encoding="utf-8")


def version_in_file() -> str | None:
    for line in text().splitlines():
        if line.startswith("Version "):
            return line.split()[1].rstrip(".")
    return None
