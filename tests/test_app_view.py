"""Pure view helpers for the dashboard (docs/APP_UX_PLAN.md). Written before the code."""
import math

import pandas as pd
import pytest

from lib import app_view as av


# ------------------------------------------------------------------------------------------- freshness
def test_freshness_thresholds_match_the_existing_header_dot():
    assert av.freshness(0)["state"] == "live" and av.freshness(20)["state"] == "live"
    assert av.freshness(20.01)["state"] == "delayed" and av.freshness(120)["state"] == "delayed"
    assert av.freshness(120.01)["state"] == "stale"
    assert [av.freshness(m)["dot"] for m in (5, 60, 500)] == ["🟢", "🟡", "🔴"]


def test_no_data_is_its_own_state_not_live():
    for bad in (None, float("nan")):
        f = av.freshness(bad)
        assert f["state"] == "none" and f["dot"] == "🔴"


def test_a_banner_only_for_stale_or_missing_data_and_it_says_stored_not_live():
    assert av.banner(av.freshness(5)["state"], "07:01", "5 min") is None
    assert av.banner(av.freshness(90)["state"], "07:01", "1.5 h") is None
    b = av.banner(av.freshness(1200)["state"], "07:01", "20.0 h")
    assert "07:01 UTC" in b and "20.0 h" in b and "stored picture" in b and "not live" in b
    assert av.banner("none", None, None) and "No data" in av.banner("none", None, None)


def test_the_briefing_note_appears_only_when_the_data_is_stale():
    assert av.briefing_note("stale") and "not live" in av.briefing_note("stale")
    assert av.briefing_note("live") is None and av.briefing_note("delayed") is None


# ------------------------------------------------------------------------------------- arrivals table
def preds():
    return pd.DataFrame({
        "callsign": ["B2", None, "C3", "D4"], "icao": ["b2", "a1", "c3", "d4"], "ac_type": ["B739", "A21N", None, "CRJ9"],
        "predicted_eta_min": [4.2, 1.2, 9.6, 2.9], "eta_lo_min": [2.0, 0.0, 7.0, None], "eta_hi_min": [6.5, 3.5, 12.0, None],
        "dist_to_apt_nm": [12.1, 1.6, 14.0, 5.5]})


def test_the_table_is_sorted_by_eta_and_shows_the_range_text_of_the_app():
    t = av.arrivals_table(preds())
    assert list(t.columns) == ["Callsign", "Type", "Distance (nm)", "ETA (range)"]
    assert list(t["Callsign"]) == ["a1", "D4", "B2", "C3"]                           # a1 has no callsign: its icao is shown
    assert list(t["ETA (range)"]) == ["1 min (0–4)", "3 min", "4 min (2–7)", "10 min (7–12)"]   # no range -> plain ETA, never a made-up one


def test_missing_callsign_falls_back_to_the_icao_and_missing_type_to_a_question_mark():
    t = av.arrivals_table(preds())
    assert t.loc[0, "Callsign"] == "a1" and t.loc[3, "Type"] == "?"


def test_the_table_is_capped_and_empty_input_gives_an_empty_table_with_the_same_columns():
    assert len(av.arrivals_table(preds(), n=2)) == 2
    e = av.arrivals_table(preds().iloc[0:0])
    assert len(e) == 0 and list(e.columns) == ["Callsign", "Type", "Distance (nm)", "ETA (range)"]


def test_distance_is_rounded_to_one_decimal():
    assert av.arrivals_table(preds()).loc[0, "Distance (nm)"] == 1.6


# --------------------------------------------------------------------------------------------- health
def row(check_type, severity, value, detail, at="2026-12-30T05:44:00Z", metric="coverage"):
    return {"checked_at": at, "check_type": check_type, "metric_name": metric, "value": value, "severity": severity, "detail": detail}


def test_health_shows_the_latest_overall_row_per_check_and_labels_replay():
    rows = [row("coverage_replay", "none", 0.777, "REPLAY v9, width 2.277 min: coverage 77.7 % on 72742 rows (floor 70 %)"),
            row("coverage_replay", "none", 0.75, "older", at="2026-12-29T05:44:00Z"),
            row("coverage", "insufficient_data", math.nan, "4 scored rows, need >= 200")]
    h = av.health_lines(rows)
    texts = [x["text"] for x in h]
    assert any("77.7" in t and "replay" in t.lower() for t in texts) and not any("older" in t for t in texts)
    assert any("not enough" in t.lower() and "200" in t for t in texts)           # insufficient data is stated, never shown as OK


def test_levels_follow_severity_and_insufficient_data_is_unknown_never_ok():
    lv = {x["level"] for x in av.health_lines([row("coverage_replay", "none", 0.8, "x")])}
    assert lv == {"ok"}
    assert {x["level"] for x in av.health_lines([row("coverage", "significant", 0.6, "x")])} == {"warn"}
    assert {x["level"] for x in av.health_lines([row("coverage", "insufficient_data", math.nan, "x")])} == {"unknown"}


def test_per_day_rows_are_not_shown_and_no_rows_says_nothing_has_run():
    per_day = [row("coverage_replay", "none", 0.7, "d", metric="coverage_2026-10-01")]
    assert [x["level"] for x in av.health_lines(per_day)] == ["unknown"] and "no range check" in av.health_lines(per_day)[0]["text"].lower()
    assert "no range check" in av.health_lines([])[0]["text"].lower()


def test_health_rejects_a_row_without_the_needed_fields():
    with pytest.raises(KeyError):
        av.health_lines([{"check_type": "coverage"}])


def test_a_replay_line_says_it_is_not_live_traffic_and_a_live_line_does_not():
    rep = av.health_lines([row("coverage_replay", "none", 0.777, "REPLAY v9: coverage 77.7 %")])[0]["text"]
    live = av.health_lines([row("coverage", "none", 0.8, "coverage 80.0 % on 300 rows")])[0]["text"]
    assert "not live traffic" in rep and "not live traffic" not in live
