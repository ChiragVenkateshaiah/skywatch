"""dashboard.py is a Streamlit page and cannot run in the unit tests: pin the UX decisions as text (docs/APP_UX_PLAN.md)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "app" / "dashboard.py").read_text()


def pos(needle):
    assert needle in SRC, needle
    return SRC.index(needle)


def test_a_stale_banner_sits_above_the_kpis_and_the_briefing():
    assert pos("app_view.banner(") < pos("k1, k2, k3, k4 = st.columns(4)") < pos("**Ops briefing**")
    assert "st.warning(_banner" in SRC


def test_the_briefing_says_when_it_describes_a_stored_picture():
    assert "app_view.briefing_note(_state)" in SRC


def test_the_kpi_tiles_use_captions_not_text_deltas():
    block = SRC[pos("k1, k2, k3, k4 = st.columns(4)"):pos('if not flags.empty:\n    st.markdown("**Alerts:**')]
    assert "delta" not in block.replace("# a caption, not a delta: a delta draws an up arrow that reads as \"it went up\"", "")
    assert block.count(".caption(") == 3


def test_the_reload_button_no_longer_contradicts_its_note():
    assert "refresh it from the chat page sidebar" not in SRC
    assert '"↻ Reload"' in SRC and "Get SkyWatch ready" in SRC


def test_the_arrivals_table_has_the_range_and_sits_with_the_map():
    assert "app_view.arrivals_table(preds)" in SRC and "hide_index=True" in SRC
    assert pos("**Inbound aircraft**") < pos("app_view.arrivals_table(preds)") < pos("**Arrival demand")


def test_the_ask_box_is_at_the_top_before_the_kpis_and_the_old_bottom_block_is_gone():
    assert pos('st.form("ask_top"') < pos("k1, k2, k3, k4 = st.columns(4)")
    assert "if sent and typed.strip():" in SRC and "ask(typed.strip())" in SRC
    assert "everything else is a question away" not in SRC
    assert SRC.count("align_page_hash(") >= 2 and pos("align_page_hash(\"dashboard\")   # right before the widget") < pos('st.form("ask_top"')


def test_the_starter_questions_are_still_there_three_of_them_with_unique_keys():
    assert re.search(r'key=f"top_\{q\}"', SRC) and SRC.count("for col, q in zip(st.columns(3), questions):") == 1


def test_the_health_panel_degrades_gracefully_and_says_the_warning_is_not_on():
    assert "data.latest_health()" in SRC and "if _health is None:" in SRC and "not readable by this App yet" in SRC
    assert "not switched on" in SRC
    data = (ROOT / "app" / "data.py").read_text()
    assert "def latest_health()" in data and "except Exception" in data and "return None" in data
    assert "ml.model_health" in data and "'coverage', 'coverage_replay'" in data
