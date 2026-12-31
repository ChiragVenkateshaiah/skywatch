"""Pure helpers for the redesigned pages (docs/APP_REDESIGN_PLAN.md, stage 1). Written before the code."""
import pandas as pd
import pytest

from lib import app_view as av

# ------------------------------------------------------------------------------------------------ chips and headers
def test_a_chip_has_a_level_class_escapes_text_and_refuses_unknown_levels():
    h = av.chip_html("Data 20.5 h old", "warn", title="Stored picture")
    assert 'class="sw-chip sw-chip-warn"' in h and "Data 20.5 h old" in h and 'title="Stored picture"' in h
    assert "<b>" not in av.chip_html("<b>x</b>", "ok") and "&lt;b&gt;" in av.chip_html("<b>x</b>", "ok")
    for level in ("ok", "warn", "bad", "info", "neutral"):
        assert f"sw-chip-{level}" in av.chip_html("x", level)
    with pytest.raises(ValueError):
        av.chip_html("x", "purple")


def test_the_header_holds_title_subtitle_and_all_chips():
    chips = [("Stored picture", "warn"), ("Model v9", "neutral")]
    h = av.header_html("Overview", "KATL arrival management", chips)
    assert 'class="sw-header"' in h and ">Overview<" in h and "KATL arrival management" in h
    assert h.count("sw-chip ") == 2 and h.index("Overview") < h.index("Stored picture")
    assert "sw-chips" not in av.header_html("T", None, [])           # no empty chip row
    assert "sw-sub" not in av.header_html("T", None, [])


def test_a_section_heading_escapes_and_has_an_optional_sub_line():
    h = av.section_html("Next <arrivals>", "soonest first")
    assert "&lt;arrivals&gt;" in h and "soonest first" in h and "sw-section" in h
    assert "sw-section-sub" not in av.section_html("T")


# ------------------------------------------------------------------------------------------ capacity risk and table
def test_bin_risk_follows_the_same_rule_as_the_genie_capacity_function():
    cap = 15.0
    assert av.bin_risk(16.0, 17.0, cap) == "OVER"
    assert av.bin_risk(15.0, 18.0, cap) == "AT_RISK"          # mean exactly at capacity is not over; q90 above it is at risk
    assert av.bin_risk(15.0, 15.0, cap) == "OK"
    assert av.bin_risk(5.0, 14.9, cap) == "OK"


def fc():
    return pd.DataFrame({"bin_start_ts": pd.to_datetime(["2026-12-30 08:00", "2026-12-30 08:15", "2026-12-30 08:30"]),
                         "predicted_q10": [1.0, 10.0, 2.0], "predicted_mean": [3.0, 16.0, 14.0], "predicted_q90": [5.0, 20.0, 16.0]})


def test_the_forecast_table_has_one_row_per_bin_with_capacity_and_risk():
    t = av.forecast_table(fc(), 60)
    assert list(t.columns) == ["Bin start (UTC)", "Predicted", "Range (q10–q90)", "Capacity", "Risk"]
    assert list(t["Bin start (UTC)"]) == ["08:00", "08:15", "08:30"] and list(t["Capacity"]) == [15.0, 15.0, 15.0]
    assert list(t["Risk"]) == ["🟢 OK", "🔴 OVER", "🟠 AT RISK"]
    assert list(t["Range (q10–q90)"]) == ["1–5", "10–20", "2–16"]
    assert len(av.forecast_table(fc().iloc[0:0], 60)) == 0


def test_forecast_table_refuses_a_nonpositive_aar():
    for bad in (0, -5):
        with pytest.raises(ValueError):
            av.forecast_table(fc(), bad)


# --------------------------------------------------------------------------------------------- what to watch
def preds():
    return pd.DataFrame({"callsign": ["DAL3143", "FFT40"], "icao": ["a", "b"], "predicted_eta_min": [1.2, 1.8],
                         "eta_lo_min": [0.0, 0.0], "eta_hi_min": [3.5, 4.1]})


def flags(n=0):
    return pd.DataFrame({"kind": ["emergency"] * n, "callsign": ["X1"] * n, "icao": ["x"] * n})


def test_watch_items_say_stored_data_first_then_the_next_landing_then_capacity_then_flags():
    items = av.watch_items(preds(), fc(), flags(0), 60, "stale")
    assert [i["level"] for i in items][0] == "warn" and "stored" in items[0]["text"].lower()
    assert any("DAL3143" in i["text"] and "1 min (0–4)" in i["text"] for i in items)
    assert any("capacity" in i["text"].lower() for i in items)
    assert any("flag" in i["text"].lower() for i in items)


def test_capacity_item_is_bad_when_a_bin_is_over_warn_when_only_the_upper_end_is_and_ok_otherwise():
    over = [i for i in av.watch_items(preds(), fc(), flags(0), 60, "live") if "capacity" in i["text"].lower()][0]
    assert over["level"] == "bad" and "08:15" in over["text"] and "1 of 3" in over["text"]
    only_q90 = fc().assign(predicted_mean=[3.0, 14.0, 14.0])
    assert [i for i in av.watch_items(preds(), only_q90, flags(0), 60, "live") if "capacity" in i["text"].lower()][0]["level"] == "warn"
    quiet = fc().assign(predicted_mean=[3.0, 4.0, 4.0], predicted_q90=[5.0, 6.0, 6.0])
    ok = [i for i in av.watch_items(preds(), quiet, flags(0), 60, "live") if "capacity" in i["text"].lower()][0]
    assert ok["level"] == "ok" and "below" in ok["text"]


def test_flags_are_listed_when_present_and_a_live_picture_has_no_stored_item():
    items = av.watch_items(preds(), fc(), flags(2), 60, "live")
    assert not any("stored" in i["text"].lower() for i in items)
    f = [i for i in items if "flag" in i["text"].lower() or "emergency" in i["text"].lower()][0]
    assert f["level"] == "bad" and "2" in f["text"]


def test_watch_items_cope_with_missing_data():
    items = av.watch_items(preds().iloc[0:0], fc().iloc[0:0], flags(0), 60, "none")
    assert items[0]["level"] == "bad" and "no data" in items[0]["text"].lower()
    assert all(i["level"] in {"ok", "warn", "bad", "info"} for i in items)


def test_a_delayed_picture_is_not_called_stored_and_only_stale_data_is():
    for state in ("live", "delayed"):
        assert not any("stored" in i["text"].lower() for i in av.watch_items(preds(), fc(), flags(0), 60, state))
    assert any("stored" in i["text"].lower() for i in av.watch_items(preds(), fc(), flags(0), 60, "stale"))


def test_the_next_landing_is_the_soonest_aircraft_whatever_the_row_order():
    p = pd.DataFrame({"callsign": ["LATE9", "SOON1"], "icao": ["a", "b"], "predicted_eta_min": [9.0, 2.0],
                      "eta_lo_min": [7.0, 0.0], "eta_hi_min": [11.0, 4.0]})
    text = [i["text"] for i in av.watch_items(p, fc(), flags(0), 60, "live") if "Next landing" in i["text"]][0]
    assert "SOON1" in text and "LATE9" not in text
