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

/* page header, chips, sections, what-to-watch */
.sw-header {{ padding: 2px 0 6px; }}
.sw-title {{ font-size: 1.75rem; font-weight: 650; color: #14213D; letter-spacing: -0.01em; line-height: 1.2; }}
.sw-sub {{ color: {MUTED}; margin-top: 2px; }}
.sw-chips {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }}
.sw-chip {{ display: inline-block; padding: 3px 11px; border-radius: 999px; font-size: 0.78rem; font-weight: 600; border: 1px solid transparent; }}
.sw-chip-ok {{ background: #E6F4EA; color: {OK_TEXT}; border-color: #BFE3CB; }}
.sw-chip-warn {{ background: #FFF4DB; color: {WARN_TEXT}; border-color: #F3D99B; }}
.sw-chip-bad {{ background: #FDE8E8; color: {BAD_TEXT}; border-color: #F3BFBF; }}
.sw-chip-info {{ background: #E3EEFF; color: #0E4399; border-color: #BFD5F7; }}
.sw-chip-neutral {{ background: #EEF2F7; color: {MUTED}; border-color: {BORDER}; }}
.sw-chips-tight {{ margin: 2px 0 6px; }}
.sw-section {{ margin: 20px 0 8px; }}
.sw-section-title {{ font-size: 1.05rem; font-weight: 650; color: #14213D; }}
.sw-section-sub {{ color: {MUTED}; font-size: 0.85rem; }}
.sw-watch {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 14px; padding: 8px 16px; }}
.sw-watch-row {{ display: flex; gap: 10px; align-items: flex-start; padding: 8px 0; border-bottom: 1px solid #EEF2F7; line-height: 1.4; }}
.sw-watch-row:last-child {{ border-bottom: none; }}
.sw-dot {{ flex: 0 0 10px; height: 10px; border-radius: 50%; margin-top: 6px; background: {MUTED}; }}
.sw-watch-ok .sw-dot {{ background: #2E9A55; }} .sw-watch-warn .sw-dot {{ background: #D99A1B; }}
.sw-watch-bad .sw-dot {{ background: #D03A3A; }} .sw-watch-info .sw-dot {{ background: {ACCENT}; }}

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
/* a card that asks for a white background marks itself with .sw-card-marker, so unbordered blocks are never painted */
[data-testid="stVerticalBlockBorderWrapper"]:has(.sw-card-marker) {{ background: {CARD}; }}
.sw-card-marker {{ display: none; }}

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
