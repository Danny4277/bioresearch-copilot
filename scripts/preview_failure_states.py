"""Render the live-report failure panel for each committed error fixture, for review.

    streamlit run scripts/preview_failure_states.py     # then ?kind=daily, rate, unknown or auth

Review aid only: it renders ``app.views.failure_panel`` exactly as the app does, from a real
classification of the fixture in ``tests/fixtures/gemini_errors/``, with "now" fixed at
2026-12-06 15:30 PST and the visitor's zone at Europe/London so the reset text is
reproducible. It never calls Gemini, and every page says *Simulated error state*.
``docs/screenshots/09-simulated-*``–``12-simulated-*`` were captured from it;
in the app itself these panels appear after a failed Generate press.
"""

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app import access, styles, views  # noqa: E402
from src.models.api_errors import classify  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "gemini_errors"
CASES = {
    "daily": ("synthetic", "429-daily-quota-failure.json"),
    "rate": ("synthetic", "429-per-minute-with-retry-info.json"),
    "unknown": ("synthetic", "429-bare.json"),
    "auth": ("real", "400-api-key-invalid.json"),
}
NOW = datetime(2026, 12, 6, 15, 30, tzinfo=ZoneInfo("America/Los_Angeles"))


class FixtureError(Exception):
    def __init__(self, body: dict):
        super().__init__(body["error"]["message"])
        self.code = body["error"]["code"]
        self.details = body


st.set_page_config(page_title="Failure states (review)", layout="wide")
styles.apply()
kind = st.query_params.get("kind", "daily")
folder, name = CASES.get(kind, CASES["daily"])
failure = classify(
    FixtureError(json.loads((FIXTURES / folder / name).read_text(encoding="utf-8"))), now=NOW
)
views.header()
st.info(
    f"**Simulated error state.** Rendered from the {folder} test fixture `{name}`, not from "
    f'a live Gemini request; "now" is fixed at {NOW:%Y-%m-%d %H:%M %Z} and the visitor\'s '
    "zone at Europe/London.",
    icon=":material/science:",
)
notice = access.quota_notice(failure, hosted=True, browser_tz="Europe/London")
views.failure_panel(notice, True, lambda mode: None)
