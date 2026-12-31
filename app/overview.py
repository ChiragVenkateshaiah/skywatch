"""SkyWatch: Overview, the manager's first page (docs/APP_REDESIGN_PLAN.md).

What to read first: the status chips, an ask box, four numbers, the few things to watch, the ops briefing, the next arrivals and
the next three hours against capacity. Detail lives one click away on Arrivals, Forecast and capacity, and in Chat with SkyWatch.
"""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

import common
import data
import style
from lib import app_view
from pagefix import align_page_hash

align_page_hash("overview")   # before any widget: Streamlit 1.38 can give the first run after a page switch another hash (pagefix.py)

ctx = common.context()
preds, fc, flags, brief, now, state = ctx["preds"], ctx["fc"], ctx["flags"], ctx["brief"], ctx["now"], ctx["state"]
common.page_header(ctx, "Overview", f"{common.APT_ICAO} arrival management: what is coming, how sure we are, and whether capacity holds")

# ------------------------------------------------------------------------- ask SkyWatch (top)
# the next aircraft to land is always in Model 1's set, so explain_eta can answer for it
subject = preds.sort_values("predicted_eta_min").iloc[0]["callsign"] if not preds.empty else None
questions = ["Which aircraft land next, and when?",
             f"Why does the model predict that {subject} lands when it does?" if subject else "How does Model 1 predict landing times?",
             "Will arrivals exceed capacity in the next three hours?"]
align_page_hash("overview")   # right before the widget: a text input here would otherwise lose its value on the first run
with st.form("ask_top", clear_on_submit=True, border=False):
    c_in, c_go = st.columns([0.84, 0.16])
    typed = c_in.text_input("Ask SkyWatch", placeholder="Ask about KATL arrivals or the models, for example: Will arrivals exceed capacity?",
                            label_visibility="collapsed")
    sent = c_go.form_submit_button("💬 Ask", use_container_width=True)
if sent and typed.strip():
    common.ask(typed.strip())
for col, q in zip(st.columns(3), questions):
    if col.button(q, use_container_width=True, key=f"top_{q}"):
        common.ask(q)

# ------------------------------------------------------------------------------------ KPIs
next3h = float(fc["predicted_mean"].sum()) if not fc.empty else float("nan")
capacity_3h = common.AAR_PER_HOUR * len(fc) / 4 if not fc.empty else float("nan")
peak_i = int(fc["predicted_mean"].values.argmax()) if not fc.empty else None
# same rounding as the ops briefing (src/lib/briefing.py): round the peak first, then subtract
headroom = (round(common.AAR_PER_BIN - round(float(fc["predicted_mean"].iloc[peak_i]), 1), 1) if peak_i is not None else float("nan"))
n_kind = flags["kind"].value_counts().to_dict() if not flags.empty else {}

k1, k2, k3, k4 = st.columns(4)
k1.markdown(app_view.kpi_html("Inbound now", "—" if preds.empty else f"{len(preds)}"), unsafe_allow_html=True)
k2.markdown(app_view.kpi_html("Predicted next 3 h", "—" if pd.isna(next3h) else f"{next3h:.0f}",
                              None if pd.isna(capacity_3h) else f"capacity {capacity_3h:.0f}",
                              "Model 2's predicted arrivals over the next 3 hours, against the AAR over the same time."), unsafe_allow_html=True)
k3.markdown(app_view.kpi_html("Peak 15-min headroom", "—" if pd.isna(headroom) else f"{headroom:+.1f}",
                              None if peak_i is None else f"at {fc['bin_start_ts'].iloc[peak_i]:%H:%M} UTC",
                              f"AAR per 15 min ({common.AAR_PER_BIN:.1f}) minus the busiest predicted bin. Negative = over capacity."),
            unsafe_allow_html=True)
k4.markdown(app_view.kpi_html("Alerts", str(sum(n_kind.values())), " · ".join(f"{n} {k.replace('_', '-')}" for k, n in n_kind.items()) or "none",
                              "Model 3 rules: emergency squawk, go-around, holding pattern, in the current Model 1 picture."), unsafe_allow_html=True)

# ------------------------------------------------------------------ what to watch + briefing
col_watch, col_brief = st.columns([0.42, 0.58])
with col_watch:
    st.markdown(app_view.section_html("What to watch", "The few lines to read first"), unsafe_allow_html=True)
    st.markdown(app_view.watch_html(app_view.watch_items(preds, fc, flags, common.AAR_PER_HOUR, state)), unsafe_allow_html=True)
with col_brief:
    st.markdown(app_view.section_html("Ops briefing", "Written by an LLM and checked against the data"), unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown('<span class="sw-card-marker"></span>', unsafe_allow_html=True)   # asks the stylesheet for a white card
        if brief.empty:
            st.caption("No ops briefing yet. It is written by the refresh (or `skywatch_brief_ops`).")
        else:
            b = brief.iloc[0]
            st.markdown(b["briefing"])
            who = "checked against the data" if b["source"] == "llm" else "template (the LLM text failed its check)"
            st.caption(f"{who} · {common.ago(b['generated_at'], now)}")
            if app_view.briefing_note(state):
                st.caption("⏳ " + app_view.briefing_note(state))

# -------------------------------------------------------------- next arrivals + demand
col_a, col_f = st.columns(2)
with col_a:
    st.markdown(app_view.section_html("Next arrivals", "Soonest first, with the range"), unsafe_allow_html=True)
    st.dataframe(app_view.arrivals_table(preds, n=6), hide_index=True, use_container_width=True)
    st.page_link("arrivals.py", label="All arrivals, the map and filters →")
with col_f:
    st.markdown(app_view.section_html("Arrival demand, next 3 hours", "Prediction and its likely range against capacity"), unsafe_allow_html=True)
    if fc.empty:
        st.info("No Model 2 forecast yet.")
    else:
        base = alt.Chart(fc).encode(x=alt.X("bin_start_ts:T", title="UTC"))
        band = base.mark_area(opacity=0.2, color=style.ACCENT).encode(y=alt.Y("predicted_q10:Q", title="arrivals per 15 min"), y2="predicted_q90:Q")
        line = base.mark_line(point=True, color=style.ACCENT).encode(y="predicted_mean:Q")
        cap = alt.Chart(pd.DataFrame({"y": [common.AAR_PER_BIN]})).mark_rule(color=style.CAPACITY, strokeDash=[6, 4]).encode(y="y:Q")
        st.altair_chart((band + line + cap).properties(height=250), use_container_width=True)
    st.page_link("forecast.py", label="Forecast and capacity, with a what-if AAR →")

# ------------------------------------------------------------------------------ model health
with st.expander("Model health: is the prediction range still right?"):
    _health = data.latest_health()
    if _health is None:
        st.caption("The range checks are not readable by this App yet (it needs SELECT on the model_health table).")
    else:
        for line in app_view.health_lines(_health):
            st.caption({"ok": "✅ ", "warn": "⚠️ ", "unknown": "ℹ️ "}[line["level"]] + line["text"])
    st.caption("The overload warning (M3) is built and tested but not switched on, so no warning state is shown here.")

st.caption(f"Data: adsb.lol (ODbL) · {common.APT_ICAO} · Model 1 `eta_touchdown@champion`, Model 2 `demand_forecast@champion`, Model 3 rules · all times UTC")
