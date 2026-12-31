"""App theme prototype (docs/APP_UX_PLAN.md, Tier 1): a theme file, a small local stylesheet, KPI cards. Written before the code."""
import re
import tomllib
from pathlib import Path

from lib import app_view as av

ROOT = Path(__file__).resolve().parents[1]
CFG = tomllib.loads((ROOT / "app" / ".streamlit" / "config.toml").read_text())
STYLE = (ROOT / "app" / "style.py").read_text()


def lum(hex_):
    r, g, b = (int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4   # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# ------------------------------------------------------------------------------------------------ the theme file
def test_the_theme_has_only_keys_this_streamlit_version_knows_and_valid_colours():
    t = CFG["theme"]
    assert set(t) <= {"base", "primaryColor", "backgroundColor", "secondaryBackgroundColor", "textColor", "font"}
    for k in ("primaryColor", "backgroundColor", "secondaryBackgroundColor", "textColor"):
        assert re.fullmatch(r"#[0-9A-Fa-f]{6}", t[k]), k
    assert t["base"] in ("light", "dark") and t["font"] in ("sans serif", "serif", "monospace")


def test_text_and_accent_colours_are_readable_on_their_surfaces():
    t = CFG["theme"]
    assert contrast(t["textColor"], t["backgroundColor"]) >= 7.0               # body text: AAA
    assert contrast(t["textColor"], t["secondaryBackgroundColor"]) >= 4.5
    assert contrast(t["primaryColor"], t["backgroundColor"]) >= 4.5            # buttons, links and the focus colour read as text too
    assert contrast("#FFFFFF", t["primaryColor"]) >= 4.5                       # white label on a primary-filled button


def test_the_status_colours_used_in_the_stylesheet_are_readable_on_white():
    for name in ("MUTED", "WARN_TEXT", "OK_TEXT", "BAD_TEXT"):
        value = re.search(rf'^{name} = "(#[0-9A-Fa-f]{{6}})"', STYLE, re.M).group(1)
        assert contrast(value, "#FFFFFF") >= 4.5, name


# ------------------------------------------------------------------------------------------------ the stylesheet
def test_the_stylesheet_loads_nothing_from_outside():
    css = STYLE
    assert not re.search(r"@import|url\(|https?://|<script|<link|<iframe|expression\(|javascript:", css, re.I)
    assert "font-family" in css and "-apple-system" in css                      # a system font stack, no web font to fetch


def test_the_stylesheet_targets_streamlit_testids_pinned_to_the_app_version():
    ids = set(re.findall(r'data-testid="([A-Za-z]+)"', STYLE))
    assert ids >= {"stAlert", "stExpander", "stSidebar"}
    assert "1.38" in STYLE                                                     # the selectors were checked against this version, and the file says so


def test_the_stylesheet_is_applied_once_for_every_page_from_the_entry_point():
    app = (ROOT / "app" / "app.py").read_text()
    assert "import style" in app and "style.apply()" in app
    assert app.index("style.apply()") < app.index(".run()")
    for page in ("overview", "arrivals", "forecast"):
        assert "style.apply()" not in (ROOT / "app" / f"{page}.py").read_text()   # not repeated per page


def test_chart_colours_come_from_the_theme_not_hard_coded_in_the_dashboard():
    dash = (ROOT / "app" / "overview.py").read_text() + (ROOT / "app" / "forecast.py").read_text()
    assert "style.ACCENT" in dash and "#4c78a8" not in dash
    assert re.search(r'^ACCENT = "#[0-9A-Fa-f]{6}"', STYLE, re.M)
    assert re.search(r'ACCENT = "(#[0-9A-Fa-f]{6})"', STYLE).group(1).lower() == CFG["theme"]["primaryColor"].lower()


# ------------------------------------------------------------------------------------------------- KPI cards
def test_a_kpi_card_has_label_value_and_sub_line_and_escapes_everything():
    h = av.kpi_html("Predicted next 3 h", "18", "capacity 270", "Model 2's predicted arrivals")
    assert 'class="sw-kpi"' in h and "Predicted next 3 h" in h and ">18<" in h and "capacity 270" in h
    assert 'title="Model 2&#x27;s predicted arrivals"' in h or "title=\"Model 2's" not in h
    evil = av.kpi_html("<b>x</b>", "<script>1</script>", "&amp;", '" onmouseover="x')
    assert "<script>" not in evil and "<b>" not in evil and 'onmouseover="x' not in evil


def test_a_kpi_card_without_a_sub_line_or_hint_still_renders():
    h = av.kpi_html("Inbound now", "64")
    assert "64" in h and "sw-kpi-sub" not in h and "title=" not in h


def test_the_pages_use_kpi_cards_with_escaped_html_not_st_metric():
    for page in ("overview", "arrivals", "forecast"):
        src = (ROOT / "app" / f"{page}.py").read_text()
        assert "app_view.kpi_html(" in src and "st.metric(" not in src and "unsafe_allow_html=True" in src, page


def test_kpi_cards_have_equal_minimum_height_and_breathing_room_below():
    block = re.search(r"\.sw-kpi \{\{(.*?)\}\}", STYLE, re.S).group(1)
    assert re.search(r"min-height:\s*\d+px", block) and re.search(r"margin-bottom:\s*\d+px", block)


def test_no_background_is_painted_on_streamlits_generic_block_wrapper():
    rule = re.search(r'\[data-testid="stVerticalBlockBorderWrapper"\] \{\{(.*?)\}\}', STYLE, re.S).group(1)
    assert "background" not in rule        # that wrapper surrounds every section, so a background there paints white boxes behind the page


def test_chip_text_is_readable_on_each_chip_background():
    pairs = {"ok": ("OK_TEXT", "#E6F4EA"), "warn": ("WARN_TEXT", "#FFF4DB"), "bad": ("BAD_TEXT", "#FDE8E8"), "neutral": ("MUTED", "#EEF2F7")}
    for level, (name, bg) in pairs.items():
        fg = re.search(rf'^{name} = "(#[0-9A-Fa-f]{{6}})"', STYLE, re.M).group(1)
        assert f"background: {bg}" in STYLE and contrast(fg, bg) >= 4.5, (level, contrast(fg, bg))
    assert contrast("#0E4399", "#E3EEFF") >= 4.5 and "color: #0E4399" in STYLE


def test_every_level_a_chip_or_watch_row_can_have_is_styled():
    for level in ("ok", "warn", "bad", "info", "neutral"):
        assert f".sw-chip-{level}" in STYLE
    for level in ("ok", "warn", "bad", "info"):
        assert f".sw-watch-{level} .sw-dot" in STYLE


def test_the_white_card_background_is_opt_in_through_a_marker_and_the_briefing_uses_it():
    assert ':has(.sw-card-marker)' in STYLE and ".sw-card-marker {{ display: none; }}" in STYLE
    assert 'class="sw-card-marker"' in (ROOT / "app" / "overview.py").read_text()
