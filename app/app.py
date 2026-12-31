"""SkyWatch — KATL Arrival Manager (Databricks App, Streamlit): the entry point.

Manager pages (Overview, Arrivals, Forecast and capacity) and Chat with SkyWatch (chat.py, docs/CHAT_PLAN.md). The Apps runtime starts this file (app.yaml).
"""

from __future__ import annotations

import os

import streamlit as st

import style

APT_ICAO = os.environ.get("SKYWATCH_APT_ICAO", "KATL")

st.set_page_config(page_title=f"SkyWatch — {APT_ICAO} Arrival Manager", layout="wide")
style.apply()   # one small local stylesheet for every page (style.py)

st.navigation({
    "Manager": [
        st.Page("overview.py", title="Overview", icon="🏠", default=True),
        st.Page("arrivals.py", title="Arrivals", icon="✈️"),
        st.Page("forecast.py", title="Forecast and capacity", icon="📈"),
        st.Page("performance.py", title="Model performance", icon="🧪"),
    ],
    "Assistant": [st.Page("chat.py", title="Chat with SkyWatch", icon="💬")],
}).run()
