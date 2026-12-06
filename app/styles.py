"""Visual identity: the small amount of CSS the theme tokens cannot express.

Colors live in ``.streamlit/config.toml`` (theme) and ``views`` (charts). Everything
here is presentation only: the wordmark, the tagline and the standing status chip.
"""

from __future__ import annotations

import streamlit as st

from app.views import ACCENT, INK, INK_2

CSS = f"""
<style>
.bc-wordmark {{ display: flex; align-items: center; gap: 0.6rem; }}
.bc-mark {{
  width: 1.15rem; height: 1.15rem; border-radius: 50%;
  background: {ACCENT};
  box-shadow: 0 0 0 0.28rem rgba(11, 124, 128, 0.16);
}}
.bc-name {{
  font-size: 1.65rem; font-weight: 700; letter-spacing: -0.01em; color: {INK};
}}
.bc-tagline {{ color: {INK_2}; font-size: 0.95rem; margin: 0.15rem 0 0.1rem 1.75rem; }}
.bc-chip {{
  display: inline-block; float: right;
  border: 1px solid rgba(11, 124, 128, 0.35); border-radius: 999px;
  padding: 0.3rem 0.8rem; font-size: 0.8rem; color: {ACCENT};
  background: rgba(11, 124, 128, 0.07);
}}
section.main h2, section.main h3 {{ letter-spacing: -0.01em; }}
</style>
"""


def apply() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
