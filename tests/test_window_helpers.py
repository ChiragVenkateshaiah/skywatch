"""More pure helpers for the collection window: matching predictions to outcomes, Model 2 against actual counts, and the data checks.
Written before the code (docs/COLLECTION_WINDOW_PLAN.md)."""
import datetime as dt

import pandas as pd
import pytest

from lib import window_asof as wa
from lib import window_checks as wc


def ts(h, m=0, s=0):
    return pd.Timestamp(2026, 12, 31, h, m, s)


# ------------------------------------------------------------------------------------------------------ match to touchdowns
def test_a_prediction_is_matched_to_the_aircrafts_first_touchdown_within_90_minutes():
    preds = pd.DataFrame({"icao": ["A", "A", "B", "C"], "snapshot_ts": [ts(19, 0), ts(21, 0), ts(19, 0), ts(19, 0)], "predicted_eta_min": [10.0, 12.0, 9.0, 8.0]})
    td = pd.DataFrame({"icao": ["A", "A", "B"], "touchdown_ts": [ts(19, 11), ts(21, 15), ts(20, 45)]})
    out = wa.match_touchdowns(preds, td)
    assert list(out["icao"]) == ["A", "A"]                                           # B lands 105 min later (outside 90), C never lands
    assert list(out["actual_eta_min"]) == [11.0, 15.0]
    assert list(out["error_min"]) == [-1.0, -3.0]                                    # predicted minus actual


def test_the_first_of_two_touchdowns_in_the_horizon_is_the_one_matched_and_one_row_each():
    preds = pd.DataFrame({"icao": ["A"], "snapshot_ts": [ts(19, 0)], "predicted_eta_min": [10.0]})
    td = pd.DataFrame({"icao": ["A", "A"], "touchdown_ts": [ts(19, 40), ts(19, 12)]})
    out = wa.match_touchdowns(preds, td)
    assert len(out) == 1 and out.iloc[0]["actual_touchdown_ts"] == ts(19, 12)


def test_a_touchdown_before_the_prediction_never_matches_and_empty_inputs_are_fine():
    preds = pd.DataFrame({"icao": ["A"], "snapshot_ts": [ts(19, 0)], "predicted_eta_min": [10.0]})
    assert len(wa.match_touchdowns(preds, pd.DataFrame({"icao": ["A"], "touchdown_ts": [ts(18, 59)]}))) == 0
    assert len(wa.match_touchdowns(preds.iloc[0:0], pd.DataFrame({"icao": ["A"], "touchdown_ts": [ts(19, 5)]}))) == 0
    assert len(wa.match_touchdowns(preds, pd.DataFrame({"icao": [], "touchdown_ts": []}))) == 0


# ------------------------------------------------------------------------------------------------- Model 2 against actual counts
def forecast_rows():
    rows = []
    for asof in (ts(19, 30), ts(19, 45)):
        for step in range(4):
            b = asof.floor("15min") + pd.Timedelta(minutes=15 * step)
            rows.append({"asof_ts": asof, "bin_start_ts": b, "horizon_step": step, "predicted_q10": 10.0, "predicted_mean": 14.0, "predicted_q90": 18.0})
    return pd.DataFrame(rows)


def test_forecast_vs_actual_scores_only_bins_that_ended_inside_the_collected_data():
    counts = {ts(19, 30): 13, ts(19, 45): 20, ts(20, 0): 14, ts(20, 15): 9, ts(20, 30): 11}
    s = wa.forecast_vs_actual(forecast_rows(), counts, data_end=ts(20, 30))       # the 20:30 bin ends at 20:45, after the data ended: not scored
    # run 19:30 -> bins 19:30, 19:45, 20:00, 20:15 (4, the last ends exactly at 20:30); run 19:45 -> 19:45, 20:00, 20:15 (3; its 20:30 bin is dropped)
    assert s["n"] == 7 and s["n_runs"] == 2
    assert s["mae"] == pytest.approx((1 + 6 + 0 + 5 + 6 + 0 + 5) / 7)             # |14 - actual| for actual 13, 20, 14, 9, 20, 14, 9


def test_forecast_vs_actual_numbers_exactly_on_a_small_case():
    f = pd.DataFrame([{"asof_ts": ts(19, 30), "bin_start_ts": ts(19, 30), "horizon_step": 0, "predicted_q10": 10.0, "predicted_mean": 14.0, "predicted_q90": 18.0},
                      {"asof_ts": ts(19, 30), "bin_start_ts": ts(19, 45), "horizon_step": 1, "predicted_q10": 10.0, "predicted_mean": 14.0, "predicted_q90": 18.0}])
    s = wa.forecast_vs_actual(f, {ts(19, 30): 13, ts(19, 45): 25}, data_end=ts(20, 0))
    assert s["n"] == 2 and s["mae"] == pytest.approx((1 + 11) / 2) and s["bias"] == pytest.approx((1 - 11) / 2)
    assert s["coverage_q10_q90"] == pytest.approx(0.5)                            # 13 inside 10..18, 25 outside


def test_a_bin_with_no_recorded_touchdown_inside_the_data_counts_as_zero_and_empty_is_empty():
    f = pd.DataFrame([{"asof_ts": ts(19, 30), "bin_start_ts": ts(19, 30), "horizon_step": 0, "predicted_q10": 0.0, "predicted_mean": 2.0, "predicted_q90": 4.0}])
    s = wa.forecast_vs_actual(f, {}, data_end=ts(20, 0))
    assert s["n"] == 1 and s["mae"] == 2.0
    e = wa.forecast_vs_actual(f.iloc[0:0], {}, data_end=ts(20, 0))
    assert e["n"] == 0 and e["mae"] is None and e["coverage_q10_q90"] is None


# --------------------------------------------------------------------------------------------------------------- data checks
def test_expected_polls_is_the_burst_length_over_the_interval_plus_the_first_poll():
    assert wc.expected_polls(14400, 15) == 961 and wc.expected_polls(0, 15) == 1 and wc.expected_polls(270, 15) == 19
    with pytest.raises(ValueError):
        wc.expected_polls(100, 0)


def test_poll_health_is_ok_only_when_nearly_all_polls_landed_with_few_errors():
    assert wc.poll_health(written=950, errors=5, expected=961)["verdict"] == "ok"
    low = wc.poll_health(written=700, errors=0, expected=961)
    assert low["verdict"] == "incomplete" and low["completeness"] == pytest.approx(700 / 961)
    err = wc.poll_health(written=900, errors=100, expected=961)
    assert err["verdict"] == "many errors"
    assert wc.poll_health(written=0, errors=0, expected=961)["verdict"] == "nothing collected"


def test_cadence_report_measures_gaps_per_aircraft_and_sub_second_timestamps():
    rows = []
    for k in range(10):
        rows.append(("A", ts(19, k)))                                           # every minute
    rows += [("B", ts(19, 0)), ("B", ts(19, 1)), ("B", ts(19, 8))]              # a 7-minute gap
    rows += [("C", ts(19, 0, 0) + pd.Timedelta(milliseconds=532)), ("C", ts(19, 1, 0) + pd.Timedelta(milliseconds=1))]
    r = wc.cadence_report(pd.DataFrame(rows, columns=["icao", "snapshot_ts"]))
    assert r["n_gaps"] == 9 + 2 + 1 and r["median_gap_s"] == 60.0
    assert r["share_gt_300s"] == pytest.approx(1 / 12) and r["share_gt_60s"] == pytest.approx(1 / 12)   # one 420 s gap; the 59.5 s and 60 s gaps are not over 60 s
    assert r["subsecond_share"] == pytest.approx(2 / 15)


def test_cadence_report_on_nothing_is_empty_not_an_error():
    r = wc.cadence_report(pd.DataFrame({"icao": [], "snapshot_ts": []}))
    assert r["n_gaps"] == 0 and r["median_gap_s"] is None


def test_a_touchdown_exactly_90_minutes_after_the_prediction_still_matches_and_91_does_not():
    preds = pd.DataFrame({"icao": ["A", "B"], "snapshot_ts": [ts(19, 0), ts(19, 0)], "predicted_eta_min": [80.0, 80.0]})
    td = pd.DataFrame({"icao": ["A", "B"], "touchdown_ts": [ts(20, 30), ts(20, 31)]})
    assert list(wa.match_touchdowns(preds, td)["icao"]) == ["A"]


def test_cadence_treats_up_to_half_a_second_of_jitter_as_on_time_and_separates_60_from_300_second_gaps():
    base = ts(19, 0)
    rows = [("A", base), ("A", base + pd.Timedelta(seconds=60.4)),         # on time (jitter)
            ("A", base + pd.Timedelta(seconds=60.4 + 61)),                 # 61 s: over 60, not over 300
            ("A", base + pd.Timedelta(seconds=60.4 + 61 + 400))]           # 400 s: over both
    r = wc.cadence_report(pd.DataFrame(rows, columns=["icao", "snapshot_ts"]))
    assert r["n_gaps"] == 3 and r["share_gt_60s"] == pytest.approx(2 / 3) and r["share_gt_300s"] == pytest.approx(1 / 3)


# ------------------------------------------------- Model 2 needs real context: no as-of run until its tail lies inside the window
def test_model_2_as_of_times_start_once_the_context_tail_is_inside_the_collected_data():
    times = wa.asof_times(ts(19).to_pydatetime().replace(tzinfo=dt.timezone.utc), ts(23).to_pydatetime().replace(tzinfo=dt.timezone.utc))
    start = ts(19).to_pydatetime().replace(tzinfo=dt.timezone.utc)
    ok = wa.demand_valid_times(times, start, tail_bins=8)                          # 8 bins = 2 hours of real context
    assert ok[0] == dt.datetime(2026, 12, 31, 21, 0, tzinfo=dt.timezone.utc) and ok[-1] == times[-1] and len(ok) == 7
    assert wa.demand_valid_times(times, start, tail_bins=4)[0] == dt.datetime(2026, 12, 31, 20, 0, tzinfo=dt.timezone.utc)   # the champion's own tail (4 bins)


def test_the_boundary_time_is_included_and_a_too_short_window_gives_none():
    start = dt.datetime(2026, 12, 31, 19, 0, tzinfo=dt.timezone.utc)
    assert wa.demand_valid_times([start + dt.timedelta(minutes=120)], start, tail_bins=8) == [start + dt.timedelta(minutes=120)]
    assert wa.demand_valid_times([start + dt.timedelta(minutes=119)], start, tail_bins=8) == []
    assert wa.demand_valid_times([], start) == []
    with pytest.raises(ValueError):
        wa.demand_valid_times([start], start, tail_bins=0)
