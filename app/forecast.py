"""SkyWatch: Forecast and capacity. Model 2's next three hours against a capacity you can change (a what-if, never stored)."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

import common
import style
from lib import app_view
from pagefix import align_page_hash

align_page_hash("forecast")
ctx = common.context()
fc = ctx["fc"]
common.page_header(ctx, "Forecast and capacity", "Arrivals expected in the next three hours, and where they would exceed what the airport can take")

aar = st.number_input("Airport acceptance rate (landings per hour), a what-if", min_value=10, max_value=120, value=int(common.AAR_PER_HOUR),
                      step=5, help="Capacity per 15-minute bin is this divided by 4. Changing it only changes this page; nothing is saved. "
                                   "The real rate is not known to SkyWatch: the default is an assumption.")
if fc.empty:
    st.info("No Model 2 forecast yet.")
    st.stop()

cap = aar / 4.0
table = app_view.forecast_table(fc, aar)
n_over = int(table["Risk"].str.contains("OVER").sum())
n_risk = int(table["Risk"].str.contains("AT RISK").sum())
peak = float(fc["predicted_mean"].max())
k1, k2, k3, k4 = st.columns(4)
k1.markdown(app_view.kpi_html("Capacity per 15 min", f"{cap:.1f}", f"AAR {aar} per hour"), unsafe_allow_html=True)
k2.markdown(app_view.kpi_html("Peak predicted", f"{peak:.1f}", f"headroom {cap - peak:+.1f}"), unsafe_allow_html=True)
k3.markdown(app_view.kpi_html("Bins over capacity", f"{n_over}", f"of {len(fc)} bins"), unsafe_allow_html=True)
k4.markdown(app_view.kpi_html("Bins at risk", f"{n_risk}", "only the upper end is over"), unsafe_allow_html=True)

st.markdown(app_view.section_html("Predicted arrivals per 15 minutes", "Line = prediction, band = likely range (q10 to q90), dashed = capacity"),
            unsafe_allow_html=True)
base = alt.Chart(fc).encode(x=alt.X("bin_start_ts:T", title="UTC"))
band = base.mark_area(opacity=0.2, color=style.ACCENT).encode(y=alt.Y("predicted_q10:Q", title="arrivals per 15 min"), y2="predicted_q90:Q")
line = base.mark_line(point=True, color=style.ACCENT).encode(y="predicted_mean:Q")
rule = alt.Chart(pd.DataFrame({"y": [cap]})).mark_rule(color=style.CAPACITY, strokeDash=[6, 4]).encode(y="y:Q")
st.altair_chart((band + line + rule).properties(height=330), use_container_width=True)

st.markdown(app_view.section_html("Bin by bin", "Risk compares the prediction, and its upper end, with capacity"), unsafe_allow_html=True)
st.dataframe(table, hide_index=True, use_container_width=True)
with st.expander("How the risk labels work"):
    st.caption("**OVER**: the predicted arrivals in the bin are above capacity. **AT RISK**: the prediction is below capacity but its upper end (q90) is above it. "
               "**OK**: even the upper end is within capacity. This only compares Model 2's numbers with a capacity you choose: SkyWatch has no gate or "
               "crew data, so it never says how many people are needed.")
