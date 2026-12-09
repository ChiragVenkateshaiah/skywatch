"""src/lib/weather.py: the as-of join must never use a METAR from the future."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from lib import weather as w  # noqa: E402


def _metar():
    return pd.DataFrame({
        "obs_ts": ["2026-11-01 12:52", "2026-11-01 13:52"],
        "wind_dir_deg": [270.0, 180.0], "wind_kt": [10.0, 20.0], "gust_kt": [None, 30.0],
        "vis_sm": [10.0, 2.0], "ceiling_ft": [99999.0, 800.0], "flight_category": ["VFR", "IFR"],
    })


def _pos(*times):
    return pd.DataFrame({"snapshot_ts": pd.to_datetime(list(times), utc=True)})


def test_a_report_uses_the_latest_metar_at_or_before_it():
    out = w.add_weather_features(_pos("2026-11-01 13:30", "2026-11-01 14:00"), _metar())
    assert out["wx_wind_kt"].tolist() == [10.0, 20.0]
    assert out["wx_ifr"].tolist() == [0.0, 1.0]
    assert round(out["wx_age_min"].iloc[0]) == 38


def test_a_metar_one_minute_later_is_never_used():
    out = w.add_weather_features(_pos("2026-11-01 13:51"), _metar())     # the 13:52 report is in the future
    assert out["wx_wind_kt"].iloc[0] == 10.0 and round(out["wx_age_min"].iloc[0]) == 59


def test_old_or_missing_weather_is_nan_not_stale_data():
    out = w.add_weather_features(_pos("2026-11-01 12:00", "2026-11-01 16:00"), _metar())
    assert out["wx_wind_kt"].isna().all() and out["wx_age_min"].isna().all()     # before the first / 124 min old


def test_row_order_is_kept_and_gust_defaults_to_wind():
    out = w.add_weather_features(_pos("2026-11-01 14:00", "2026-11-01 13:00"), _metar())   # unsorted input
    assert out["wx_wind_kt"].tolist() == [20.0, 10.0]
    assert out["wx_gust_kt"].tolist() == [30.0, 10.0]


def test_runway_components():
    assert tuple(round(x, 6) for x in w.runway_components(270, 10)) == (10.0, 0.0)
    head, cross = w.runway_components(180, 10)         # from the south: all crosswind
    assert round(head, 6) == 0 and round(cross, 6) == 10
    head, _ = w.runway_components(90, 10)              # from the east: the other runway end faces it
    assert round(head, 6) == 10
    assert w.runway_components(math.nan, 0) == (0.0, 0.0)
    assert all(math.isnan(x) for x in w.runway_components(math.nan, 6))


def test_folds_test_every_day_once_with_its_pair():
    pairs = {f"2025-01-{i:02d}": f"2024-01-{i:02d}" for i in range(1, 21)}
    folds = w.make_folds(list(pairs), pairs)
    days = [d for f in folds for d in f]
    assert len(folds) == 5 and all(len(f) == 8 for f in folds) and len(days) == len(set(days)) == 40
    assert all(pairs[d] in f for f in folds for d in f if d in pairs)


def test_the_pass_rule_needs_all_three():
    assert w.fog_verdict([0.05] * 15 + [-0.01] * 5, [0.0] * 20)[0]
    assert not w.fog_verdict([0.05] * 14 + [-0.01] * 6, [0.0] * 20)[0]       # too few wins
    assert not w.fog_verdict([0.01] * 20, [0.0] * 20)[0]                     # gain too small
    assert not w.fog_verdict([0.05] * 20, [-0.02] * 20)[0]                   # clear days got worse


def test_signed_flow_tells_west_from_east():
    assert round(w.signed_headwind(270, 10), 6) == 10 and round(w.signed_headwind(90, 10), 6) == -10
    assert round(w.signed_headwind(180, 10), 6) == 0 and w.signed_headwind(math.nan, 0) == 0.0
    assert math.isnan(w.signed_headwind(math.nan, 6))
    out = w.add_weather_features(_pos("2026-11-01 13:30"), _metar())
    assert round(out["wx_flow_kt"].iloc[0], 6) == 10          # the 12:52 report: wind from 270 at 10 kt


def test_day_folds_and_the_production_rule():
    days = [f"2025-01-{i:02d}" for i in range(1, 28)]
    folds = w.make_day_folds(days)
    assert len(folds) == 5 and sorted(d for f in folds for d in f) == days
    assert w.prod_verdict([0.04] * 19 + [-0.01] * 8)[0]
    assert not w.prod_verdict([0.04] * 18 + [-0.01] * 9)[0]            # 18 wins
    assert not w.prod_verdict([0.015] * 27)[0]                          # gain below 2 %
    assert not w.prod_verdict([0.05] * 26 + [-0.12])[0]                 # one day -12 %
