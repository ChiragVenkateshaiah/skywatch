"""SkyWatch App look (docs/APP_UX_PLAN.md, Tier 1): one small stylesheet, applied once from app.py for every page.

Local only: a system font stack, no web font, no image, no URL (the App's network is not assumed to reach outside hosts).
The selectors use Streamlit's data-testid names and class names as they are in Streamlit 1.38.0, the version the App is pinned to; a newer
Streamlit may rename them, and then the styles simply stop applying (nothing breaks). The accent equals `primaryColor` in .streamlit/config.toml.
"""
from __future__ import annotations

import streamlit as st

ACCENT = "#1559C7"        # equals primaryColor in .streamlit/config.toml (tests/test_app_theme.py keeps the two equal)
CAPACITY = "#C62828"      # the capacity line on the demand chart
MUTED = "#55627A"         # secondary text
WARN_TEXT = "#8A5A00"
OK_TEXT = "#1B6B3A"
BAD_TEXT = "#A32020"
BORDER = "#DCE4EE"
CARD = "#FFFFFF"

CSS = f"""
<style>
.stApp {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }}
.block-container {{ padding-top: 2.4rem; max-width: 1280px; }}
h1, h2, h3 {{ letter-spacing: -0.01em; }}
[data-testid="stSidebar"] {{ border-right: 1px solid {BORDER}; }}

/* KPI cards */
.sw-kpi {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 14px; padding: 14px 18px 12px;
          box-shadow: 0 1px 2px rgba(20, 33, 61, 0.06); min-height: 118px; margin-bottom: 16px; }}
.sw-kpi-label {{ color: {MUTED}; font-size: 0.82rem; font-weight: 600; letter-spacing: 0.02em; }}
.sw-kpi-value {{ color: #14213D; font-size: 2.1rem; font-weight: 650; line-height: 1.15; margin-top: 2px; font-variant-numeric: tabular-nums; }}
.sw-kpi-sub {{ color: {MUTED}; font-size: 0.85rem; margin-top: 2px; }}

/* banners, cards, panels */
[data-testid="stAlert"] {{ border-radius: 12px; }}
[data-testid="stExpander"] {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}
/* every vertical block uses this wrapper (bordered or not): style only its corner and border colour, never a background */
[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius: 14px; border-color: {BORDER}; }}

/* starter questions and buttons */
.stButton > button, [data-testid="stFormSubmitButton"] > button {{ border-radius: 10px; border: 1px solid #C5D3E6; background: {CARD};
          transition: border-color 0.12s ease, box-shadow 0.12s ease; }}
.stButton > button:hover, [data-testid="stFormSubmitButton"] > button:hover {{ border-color: {ACCENT}; color: {ACCENT};
          box-shadow: 0 1px 4px rgba(21, 89, 199, 0.18); }}
[data-testid="stTextInput"] input {{ border-radius: 10px; }}
</style>
"""


def apply() -> None:
    """Inject the stylesheet. Called once from app.py, before the pages run."""
    st.markdown(CSS, unsafe_allow_html=True)
