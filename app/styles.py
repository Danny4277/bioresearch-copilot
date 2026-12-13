"""Visual identity: the small amount of CSS the theme tokens cannot express.

A deep-blue base with bold white accents. Colors live in ``.streamlit/config.toml``
(theme) and ``views`` (charts, which carry their own dark-surface steps). Everything
here is presentation only: the wordmark, the tagline and the standing status chip.
"""

from __future__ import annotations

import streamlit as st

from app.views import ACCENT, INK, INK_2, SURFACE

CSS = f"""
<style>
.bc-wordmark {{ display: flex; align-items: center; gap: 0.6rem; }}
.bc-mark {{
  width: 1.25rem; height: 1.25rem; border-radius: 50%; box-sizing: border-box;
  border: 0.22rem solid {ACCENT};
  background: radial-gradient(circle, {ACCENT} 0 30%, transparent 33%);
}}
.bc-name {{
  font-size: 1.65rem; font-weight: 700; letter-spacing: -0.01em; color: {INK};
}}
.bc-tagline {{ color: {INK_2}; font-size: 0.95rem; margin: 0.15rem 0 0.1rem 1.75rem; }}
.bc-former {{ color: {INK_2}; font-size: 0.78rem; opacity: 0.85; margin: 0 0 0.1rem 1.75rem; }}
.bc-chip {{
  display: inline-block; float: right;
  border: 1px solid rgba(255, 255, 255, 0.45); border-radius: 999px;
  padding: 0.3rem 0.8rem; font-size: 0.8rem; font-weight: 600; color: {ACCENT};
  background: rgba(255, 255, 255, 0.08);
}}
section.main h2, section.main h3 {{ letter-spacing: -0.01em; }}
/* Primary buttons are the white accent; Streamlit draws their label white too, which made
   an enabled "Generate report" unreadable. Deep-blue ink on the white accent instead. */
button[kind="primary"]:not(:disabled), button[kind="primaryFormSubmit"]:not(:disabled),
button[kind="primary"]:not(:disabled) *, button[kind="primaryFormSubmit"]:not(:disabled) * {{
  color: {SURFACE} !important;
}}
/* Altair draws on its own canvas: keep it on the page's deep blue. */
.stVegaLiteChart, .stVegaLiteChart canvas {{ background: {SURFACE} !important; }}
</style>
"""


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
