"""SkyWatch: Arrivals. The map, filters, and every inbound aircraft with its predicted time and range."""
from __future__ import annotations

import streamlit as st

import common
from lib import app_view
from pagefix import align_page_hash

align_page_hash("arrivals")
ctx = common.context()
preds, flags = ctx["preds"], ctx["flags"]
common.page_header(ctx, "Arrivals", "Every inbound aircraft: where it is, when it lands, and how sure the model is")

if preds.empty:
    st.info("No inbound aircraft in the latest Model 1 run.")
    st.stop()

f1, f2 = st.columns([0.5, 0.5])
max_eta = f1.slider("Landing within (minutes)", min_value=5, max_value=60, value=60, step=5,
                    help="Shows aircraft whose predicted time to touchdown is at most this many minutes.")
types = sorted(preds["ac_type"].dropna().unique())
chosen = f2.multiselect("Aircraft types", types, placeholder="All types")
view = preds[preds["predicted_eta_min"] <= max_eta]
if chosen:
    view = view[view["ac_type"].isin(chosen)]

c1, c2, c3 = st.columns(3)
c1.markdown(app_view.kpi_html("Shown", f"{len(view)}", f"of {len(preds)} inbound"), unsafe_allow_html=True)
c2.markdown(app_view.kpi_html("Soonest", "—" if view.empty else f"{view['predicted_eta_min'].min():.1f} min", "predicted"), unsafe_allow_html=True)
c3.markdown(app_view.kpi_html("Median", "—" if view.empty else f"{view['predicted_eta_min'].median():.1f} min", "predicted"), unsafe_allow_html=True)

col_map, col_table = st.columns([0.58, 0.42])
with col_map:
    st.markdown(app_view.section_html("Map", "Hover a dot for the callsign, type and ETA with its range"), unsafe_allow_html=True)
    common.render_map(view, flags)
with col_table:
    st.markdown(app_view.section_html("Table", "Soonest first; the range is readable without hovering"), unsafe_allow_html=True)
    table = app_view.arrivals_table(view, n=len(view))
    st.dataframe(table, hide_index=True, use_container_width=True, height=470)
    st.download_button("Download as CSV", table.to_csv(index=False).encode("utf-8"), file_name="skywatch_arrivals.csv", mime="text/csv",
                       disabled=table.empty)
