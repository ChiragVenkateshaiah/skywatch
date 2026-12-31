"""SkyWatch: Model performance. What the ML models are, how well they did, and how sure their ranges are (docs/APP_REDESIGN_PLAN.md, stage 2).

Everything here is read from tables written by jobs; a table this App cannot read yet is said so, never filled with a guess.
Replayed checks (old days scored again) are labelled as replays, not live.
"""
from __future__ import annotations

import streamlit as st

import common
import data
from lib import app_view
from pagefix import align_page_hash

align_page_hash("performance")
ctx = common.context()
common.page_header(ctx, "Model performance", "Which model is live, how well it did on a day it had not seen, and how far to trust its range")


@st.cache_data(ttl=300)
def _load():
    return data.model_card_rows(), data.promotion_history(), data.range_widths(), data.coverage_history()


cards_raw, history_raw, widths_raw, cov_raw = _load()
NOT_READABLE = "Not readable by this App yet: it needs SELECT on `{}`."

# ----------------------------------------------------------------------------------------------------- model card
st.markdown(app_view.section_html("Model 1: time to touchdown", "The champion is what the App uses; a challenger is a candidate waiting for the promotion gate"),
            unsafe_allow_html=True)
if cards_raw is None:
    st.info(NOT_READABLE.format("skywatch.ml.model_card") + " The table is written by the job `skywatch-publish-model-card`.")
elif not cards_raw:
    st.info("The model card has no rows yet. Run the job `skywatch-publish-model-card` once.")
else:
    cards = app_view.model_cards(cards_raw)
    for col, c in zip(st.columns(len(cards)), cards):
        sub = "baseline " + (f"{c['baseline']:.2f} min" if c["baseline"] is not None else "not recorded")
        if c["improvement_pct"] is not None:
            sub += f" · {c['improvement_pct']:.1f}% lower"
        col.markdown(app_view.kpi_html(f"{c['alias'].capitalize()} · v{c['version']}", "not recorded" if c["test_mae"] is None else f"{c['test_mae']:.2f} min",
                                       sub, "Test error: the average gap between predicted and actual time to touchdown, on a day held out from training."),
                     unsafe_allow_html=True)
    notes = []
    for c in cards:
        bits = [f"gate {c['gate_verdict']}" if c["gate_verdict"] else None, f"test day {c['test_date']}" if c["test_date"] else None,
                f"day filter {c['day_filter']}" if c["day_filter"] else None]
        notes.append(f"**{c['alias']} v{c['version']}**: " + (", ".join(b for b in bits if b) or "no gate details recorded"))
    st.caption(" · ".join(notes))
    st.caption("The baseline is a simple distance-over-speed estimate. Lower error is better. A model's numbers come from one held-out day, so read small differences with care.")

# ------------------------------------------------------------------------------------------------ gate history
st.markdown(app_view.section_html("Promotion history", "Each time a challenger faced the champion: the verdict and why. A pass is not a promotion until it is applied"),
            unsafe_allow_html=True)
if history_raw is None:
    st.info(NOT_READABLE.format("skywatch.ml.promotion_audit"))
elif not history_raw:
    st.caption("No promotion decisions have been logged yet.")
else:
    st.dataframe(app_view.history_table(history_raw), hide_index=True, use_container_width=True)

# ------------------------------------------------------------------------------------------------ range and coverage
st.markdown(app_view.section_html("Prediction range", "How wide the range is for each model, and how often reality fell inside it"), unsafe_allow_html=True)
live_version = int(ctx["preds"]["model_version"].max()) if not ctx["preds"].empty and "model_version" in ctx["preds"] else None
status = app_view.range_status(widths_raw, live_version)
{"ok": st.success, "bad": st.error, "info": st.info}.get(status["level"], st.info)(status["text"])
if widths_raw:
    st.dataframe(app_view.range_table(widths_raw), hide_index=True, use_container_width=True)
    st.caption("The range is the prediction plus or minus the half-width, set from past errors on days the model had not seen. The check coverage is the share "
               "of those landings that fell inside it; the target is 80 %, and the rule flags a model below 70 %.")
with st.expander("Recent coverage checks"):
    if cov_raw is None:
        st.caption(NOT_READABLE.format("skywatch.ml.model_health"))
    elif not cov_raw:
        st.caption("No coverage checks have been recorded.")
    else:
        for r in cov_raw[:8]:
            label = "replay of past days" if r.get("check_type") == "coverage_replay" else "live traffic"
            st.caption(f"{str(r['checked_at'])[:16]} UTC · {label} · coverage {100 * float(r['value']):.1f} % · {r['severity']}")
    st.caption("Live checks need scored live traffic, which the demo rarely has; replay checks score old days again and are always labelled so.")
with st.expander("What is not shown, and why"):
    st.caption("Drift monitoring and scored live predictions are not collected yet, so there is nothing to show for them. The overload warning (Model 3) is built "
               "and tested but not switched on. Nothing on this page is estimated to fill a gap.")
