"""Shared pieces for every page of the App: constants, cached loaders, the page header, the map and ask().

Panels read Delta tables written by the batch scoring jobs (no live endpoint on Free Edition): freshness is the scoring cadence,
or the last refresh. A stored (old) picture is said out loud on every page.
"""
from __future__ import annotations

import datetime as dt
import os

import pandas as pd
import pydeck as pdk
import streamlit as st

import data
from lib import app_view, range_text

APT_ICAO = os.environ.get("SKYWATCH_APT_ICAO", "KATL")
APT_LAT = float(os.environ.get("SKYWATCH_APT_LAT", "33.6407"))
APT_LON = float(os.environ.get("SKYWATCH_APT_LON", "-84.4277"))
AAR_PER_HOUR = float(os.environ.get("SKYWATCH_AAR_PER_HOUR", "90"))
AAR_PER_BIN = AAR_PER_HOUR / 4.0

# ETA bands for the map: (upper-bound minutes, label, [r,g,b])
ETA_BANDS = [(10, "≤ 10 min", [46, 160, 67]), (25, "10–25 min", [219, 149, 40]), (999, "> 25 min", [120, 120, 200])]
KIND_RING = {"emergency": [214, 39, 40], "go_around": [239, 85, 59], "holding": [255, 140, 0]}
# a flag older than this before the current Model 1 run is not current (same rule as lib/briefing.build_facts and the chat tool)
FLAGS_WINDOW = pd.Timedelta(minutes=15)


def eta_colour(mins: float) -> list:
    for hi, _, rgb in ETA_BANDS:
        if mins <= hi:
            return rgb
    return [120, 120, 120]


def span(mins: float) -> str:
    """'45 min' / '6.5 h' / '34 days' for a duration in minutes."""
    if mins < 90:
        return f"{mins:.0f} min"
    if mins < 48 * 60:
        return f"{mins / 60:.1f} h"
    return f"{mins / 1440:.0f} days"


def ago(ts, now) -> str:
    if ts is None or pd.isna(ts):
        return "—"
    mins = (now - ts.to_pydatetime()).total_seconds() / 60.0
    return "just now" if mins < 1 else f"{span(mins)} ago"


@st.cache_data(ttl=60)
def load():
    return data.latest_predictions(), data.latest_demand_forecast()


@st.cache_data(ttl=60)
def load_flags():
    try:   # Model 3 is optional: the table exists only after score_irregularities has run once
        return data.latest_irregularity_flags(APT_ICAO)
    except Exception:
        return pd.DataFrame()


@st.cache_data(ttl=60)
def load_briefing():
    try:   # optional: ops_briefings exists only after skywatch_brief_ops has run once
        return data.latest_briefing(APT_ICAO)
    except Exception:
        return pd.DataFrame()


def context() -> dict:
    """Everything a page needs, loaded once: predictions, forecast, flags, briefing, the clock, and the data's age and state."""
    try:
        preds, fc = load()
    except Exception as exc:   # surface config / grant problems instead of a blank page
        st.error(f"Could not load data from the warehouse: {exc}")
        st.stop()
    now = dt.datetime.now(dt.timezone.utc)
    as_of = preds["scored_at"].max() if not preds.empty else None
    flags = load_flags()
    if not flags.empty and as_of is not None and flags["scored_at"].max() < as_of - FLAGS_WINDOW:
        flags = flags.iloc[0:0]
    age = None if as_of is None or pd.isna(as_of) else (now - as_of.to_pydatetime()).total_seconds() / 60
    return {"preds": preds, "fc": fc, "flags": flags, "brief": load_briefing(), "now": now, "as_of": as_of, "age_min": age,
            "state": app_view.freshness(age)["state"]}


def ask(question: str) -> None:
    """Open Chat with SkyWatch with `question` already asked (chat.py picks it up)."""
    st.session_state["pending_question"] = question
    st.switch_page("chat.py")


def page_header(ctx: dict, title: str, subtitle: str) -> None:
    """The header every page shares: title, subtitle, status chips (data age, model, AAR) and Reload; then the stored-picture banner."""
    state, age, as_of, preds = ctx["state"], ctx["age_min"], ctx["as_of"], ctx["preds"]
    chips = []
    if state == "none":
        chips.append(("No data yet", "bad"))
    elif state == "stale":
        chips.append((f"Stored picture · {span(age)} old", "warn"))
    elif state == "delayed":
        chips.append((f"Data {span(age)} old", "warn"))
    else:
        chips.append((f"Live · {span(age)} old", "ok"))
    if as_of is not None and not pd.isna(as_of):
        chips.append((f"As of {as_of:%H:%M} UTC", "neutral"))
    if not preds.empty and "model_version" in preds:
        chips.append((f"Model 1 v{int(preds['model_version'].max())}", "neutral"))
    chips.append((f"AAR {AAR_PER_HOUR:.0f}/h (assumed)", "neutral"))
    left, right = st.columns([0.86, 0.14])
    left.markdown(app_view.header_html(title, subtitle, chips), unsafe_allow_html=True)
    right.write("")
    if right.button("↻ Reload", use_container_width=True,
                    help="Reloads the latest stored picture. New data needs a refresh run: Get SkyWatch ready, in the chat page sidebar."):
        st.cache_data.clear()
        st.rerun()
    banner = app_view.banner(state, None if age is None else f"{as_of:%H:%M}", None if age is None else span(age))
    if banner:
        st.warning(banner, icon="⏳")


def render_map(preds: pd.DataFrame, flags: pd.DataFrame) -> pd.DataFrame | None:
    """The inbound-aircraft map (tooltip = callsign, type and the ETA with its range). Returns the plotted rows."""
    mappable = preds.dropna(subset=["lat", "lon"]) if not preds.empty else preds
    if mappable.empty:
        st.info("No inbound aircraft with a position in the latest Model 1 run.")
        return None
    md = mappable.copy()
    md["colour"] = md["predicted_eta_min"].apply(eta_colour)
    md["tip"] = (md["callsign"].fillna(md["icao"]) + " · " + md["ac_type"].fillna("?") + " · ETA "
                 + md.apply(lambda r: range_text.eta_text(r["predicted_eta_min"], r["eta_lo_min"], r["eta_hi_min"]), axis=1))
    layers = [pdk.Layer("ScatterplotLayer", data=md, get_position="[lon, lat]", get_fill_color="colour", get_radius=2200,
                        pickable=True, opacity=0.85)]
    fm = flags.dropna(subset=["lat", "lon"]) if not flags.empty else flags
    if not fm.empty:
        fm = fm.copy()
        fm["ring"] = fm["kind"].map(lambda k: KIND_RING.get(k, [120, 120, 120]))
        fm["tip"] = fm["callsign"].fillna(fm["icao"]) + " · " + fm["kind"].str.replace("_", "-")
        layers.append(pdk.Layer("ScatterplotLayer", data=fm, get_position="[lon, lat]", filled=False, stroked=True,
                                get_line_color="ring", line_width_min_pixels=3, get_radius=6000, pickable=True))
    layers.append(pdk.Layer("ScatterplotLayer", data=pd.DataFrame([{"lon": APT_LON, "lat": APT_LAT}]), get_position="[lon, lat]",
                            get_fill_color="[30,30,30]", get_radius=3000))
    st.pydeck_chart(pdk.Deck(map_style=None, layers=layers, tooltip={"text": "{tip}"},
                             initial_view_state=pdk.ViewState(latitude=APT_LAT, longitude=APT_LON, zoom=7)))   # Streamlit 1.38: no height argument
    st.caption("Dot colour = predicted ETA (" + " · ".join(lbl for _, lbl, _ in ETA_BANDS) + ") · rings = alerts · black dot = " + APT_ICAO)
    if md["eta_lo_min"].notna().any():
        cap = range_text.caption_for(md["halfwidth_min"])       # says what the shown widths are: one fixed margin, or one per distance
        if cap:
            st.caption(cap)
    return md
