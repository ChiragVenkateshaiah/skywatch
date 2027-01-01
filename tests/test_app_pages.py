"""The App's pages are Streamlit scripts and cannot run in the unit tests: pin the structure and the UX decisions as text (docs/APP_REDESIGN_PLAN.md)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
PAGES = {name: (APP / f"{name}.py").read_text() for name in ("overview", "arrivals", "forecast", "performance")}
COMMON = (APP / "common.py").read_text()
ENTRY = (APP / "app.py").read_text()
OV = PAGES["overview"]


def pos(text, needle):
    assert needle in text, needle
    return text.index(needle)


# ------------------------------------------------------------------------------------------------------ navigation
def test_the_entry_point_groups_five_pages_under_manager_and_assistant():
    assert '"Manager": [' in ENTRY and '"Assistant": [' in ENTRY
    for page in ("overview.py", "arrivals.py", "forecast.py", "performance.py", "chat.py"):
        assert f'st.Page("{page}"' in ENTRY and (APP / page).exists(), page
    assert ENTRY.count("default=True") == 1 and 'st.Page("overview.py"' in ENTRY.split("default=True")[0].splitlines()[-1]
    assert not (APP / "dashboard.py").exists()                          # replaced by overview.py, no stale copy left behind


def test_every_page_aligns_the_page_hash_with_its_own_url_path_before_any_widget():
    for name, src in PAGES.items():
        assert f'align_page_hash("{name}")' in src, name
        assert pos(src, f'align_page_hash("{name}")') < pos(src, "common.page_header(") if "common.page_header(" in src else True
    assert OV.count('align_page_hash("overview")') >= 2                 # again right before the text input


def test_no_page_sets_the_page_config_or_the_style_only_the_entry_point_does():
    for name, src in PAGES.items():
        assert "set_page_config" not in src and "style.apply()" not in src, name
    assert "set_page_config" in ENTRY and "style.apply()" in ENTRY


# ----------------------------------------------------------------------------------------------------- shared header
def test_the_shared_header_has_status_chips_a_reload_with_a_tooltip_and_the_stored_banner():
    for needle in ("app_view.header_html(", "Stored picture", "AAR {AAR_PER_HOUR:.0f}/h (assumed)", "st.warning(banner", '"↻ Reload"',
                   "Get SkyWatch ready"):
        assert needle in COMMON, needle
    assert "refresh it from the chat page sidebar" not in COMMON
    for name, src in PAGES.items():
        assert "common.page_header(ctx," in src, name                   # every page says how fresh its data is


def test_ask_sends_the_question_to_the_chat_page():
    assert 'st.session_state["pending_question"] = question' in COMMON and 'st.switch_page("chat.py")' in COMMON


# --------------------------------------------------------------------------------------------------------- overview
def test_overview_order_header_ask_kpis_watch_briefing_arrivals_forecast():
    order = ["common.page_header(", 'st.form("ask_top"', "k1, k2, k3, k4 = st.columns(4)", "What to watch", "Ops briefing", "Next arrivals",
             "Arrival demand, next 3 hours"]
    idx = [pos(OV, o) for o in order]
    assert idx == sorted(idx), order


def test_overview_ask_box_and_three_starter_questions_with_unique_keys():
    assert "if sent and typed.strip():" in OV and "common.ask(typed.strip())" in OV
    assert re.search(r'key=f"top_\{q\}"', OV) and OV.count("for col, q in zip(st.columns(3), questions):") == 1
    assert "everything else is a question away" not in OV


def test_overview_has_the_watch_list_the_briefing_note_and_links_to_the_detail_pages():
    assert "app_view.watch_html(app_view.watch_items(" in OV and "app_view.briefing_note(state)" in OV
    assert 'st.page_link("arrivals.py"' in OV and 'st.page_link("forecast.py"' in OV
    assert "app_view.arrivals_table(preds, n=6)" in OV


def test_overview_keeps_the_model_health_panel_that_degrades_gracefully():
    assert "data.latest_health()" in OV and "if _health is None:" in OV and "not readable by this App yet" in OV and "not switched on" in OV


# ----------------------------------------------------------------------------------------------------------- KPI cards
def test_no_page_uses_st_metric_or_text_deltas():
    for name, src in PAGES.items():
        assert "st.metric(" not in src and "delta=" not in src, name
    assert PAGES["overview"].count("app_view.kpi_html(") == 4 and PAGES["forecast"].count("app_view.kpi_html(") == 4
    assert PAGES["arrivals"].count("app_view.kpi_html(") == 3


# ----------------------------------------------------------------------------------------------------------- arrivals
def test_arrivals_has_filters_the_map_the_table_with_range_and_a_csv_download():
    a = PAGES["arrivals"]
    assert '.slider("Landing within (minutes)"' in a and ".multiselect(" in a
    assert "common.render_map(view, flags)" in a and "app_view.arrivals_table(view, n=len(view))" in a and "hide_index=True" in a
    assert 'st.download_button("Download as CSV"' in a and 'mime="text/csv"' in a
    assert pos(a, ".slider(") < pos(a, "common.render_map(")


def test_the_map_tooltip_and_caption_use_the_shared_range_formatter():
    assert re.search(r"^from lib import .*\brange_text\b", COMMON, re.M)
    assert 'range_text.eta_text(r["predicted_eta_min"], r["eta_lo_min"], r["eta_hi_min"])' in COMMON
    assert "range_text.caption_for(" in COMMON and 'md["eta_lo_min"].notna().any()' in COMMON   # the caption only when a range exists


# ----------------------------------------------------------------------------------------------------------- forecast
def test_forecast_has_a_what_if_aar_that_is_never_saved_and_says_it_has_no_crew_data():
    f = PAGES["forecast"]
    assert "st.number_input(" in f and "nothing is saved" in f and "app_view.forecast_table(fc, aar)" in f
    assert "no gate or" in f and "crew data" in f and "never says how many people are needed" in f
    assert "execute(" not in f and "INSERT" not in f.upper()            # read-only: the what-if cannot write anything
    assert "common.AAR_PER_HOUR" in f and "int(common.AAR_PER_HOUR)" in f


def test_the_demand_chart_uses_the_theme_colours_not_hard_coded_ones():
    for name in ("overview", "forecast"):
        assert "style.ACCENT" in PAGES[name] and "style.CAPACITY" in PAGES[name] and "#4c78a8" not in PAGES[name], name


def test_the_map_call_uses_only_arguments_streamlit_1_38_accepts():
    """Found by a local smoke run, not by text tests: st.pydeck_chart(height=...) raised a TypeError on the Arrivals page in Streamlit 1.38."""
    call = COMMON[COMMON.index("st.pydeck_chart("):]
    call = call[:call.index("\n    st.caption")]
    assert "height=" not in call and "def render_map(preds: pd.DataFrame, flags: pd.DataFrame)" in COMMON


# ------------------------------------------------------------------------------------------------------ performance
def test_performance_page_reads_four_tables_and_says_so_when_one_is_not_readable():
    p = PAGES["performance"]
    for fn in ("model_card_rows()", "promotion_history()", "range_widths()", "coverage_history()"):
        assert f"data.{fn}" in p, fn
    assert p.count("Not readable by this App yet") == 1 and p.count("NOT_READABLE.format(") == 3   # one message for the three tables read directly; range widths use range_status
    for t in ("model_card", "promotion_audit", "model_health"):
        assert f"skywatch.ml.{t}" in p, t


def test_performance_page_never_fills_a_gap_and_labels_replays():
    p = PAGES["performance"]
    assert '"not recorded" if c["test_mae"] is None' in p and "replay of past days" in p and "live traffic" in p
    assert "Nothing on this page is estimated to fill a gap" in p and "st.metric(" not in p
    assert "app_view.range_status(widths_raw, live_version)" in p and "app_view.history_table(history_raw)" in p


def test_the_new_data_readers_degrade_to_none_and_only_read():
    d = (APP / "data.py").read_text()
    assert "def _read_or_none(" in d and d.count("return _read_or_none(") == 4
    body = d[d.index("def _read_or_none"):]
    assert "except Exception" in body and "return None" in body and "INSERT" not in body.upper() and "DELETE" not in body.upper()
    assert "ml.model_card" in d and "ml.promotion_audit" in d and "ml.eta_interval" in d


def test_the_publish_job_is_on_demand_print_only_by_default_and_reads_the_registry_not_the_app():
    job = (ROOT / "resources" / "skywatch.modelcard.job.yml").read_text()
    assert 'default: "false"' in job and "schedule" not in job.lower().replace("no schedule", "") and "publish_model_card.py" in job
    nb = (ROOT / "src" / "publish_model_card.py").read_text()
    assert 'WRITE = dbutils.widgets.get("write") == "true"' in nb and "if not WRITE:" in nb
    assert nb.index("if not WRITE:") < nb.index("saveAsTable(")             # the write comes only after the print-only exit
    assert "set_registered_model_alias" not in nb and "transition" not in nb       # it never changes an alias


def test_the_predictions_query_returns_the_model_version_the_header_and_performance_page_need():
    """Found on the first local render of the performance page: the header chip and 'which model is live' were silently empty."""
    d = (APP / "data.py").read_text()
    sql = d[d.index("def latest_predictions"):d.index("def latest_demand_forecast")] if "def latest_demand_forecast" in d else d
    assert "scored_at, model_version," in sql
    assert "preds['model_version']" in COMMON and 'ctx["preds"]["model_version"]' in PAGES["performance"]


# ------------------------------------------------------------------------------------------------------------ chat
CHAT = (APP / "chat.py").read_text()


def test_chat_shows_source_chips_history_and_export_and_keeps_feedback():
    assert "app_view.chips_html(app_view.source_chips(t.calls))" in CHAT
    assert "app_view.start_new(" in CHAT and "app_view.open_past(" in CHAT and 'key=f"past_{i}"' in CHAT
    assert 'st.download_button("Export this conversation"' in CHAT and 'mime="text/markdown"' in CHAT and "disabled=not _all" in CHAT
    assert 'st.feedback("thumbs"' in CHAT and "save_feedback" in CHAT


def test_chat_history_is_session_only_and_says_so_and_adds_no_new_writes():
    assert "(not saved across sessions)" in CHAT and "History lasts for this visit only" in CHAT
    assert CHAT.count("data.execute(") == 2                      # still only the audit insert and the feedback update


def test_chat_keeps_the_page_hash_alignment_and_the_pending_question_path():
    assert CHAT.count('align_page_hash("chat")') >= 2 and 'st.session_state.pop("pending_question", None)' in CHAT
    assert 'st.title("' not in CHAT and "app_view.header_html(" in CHAT
