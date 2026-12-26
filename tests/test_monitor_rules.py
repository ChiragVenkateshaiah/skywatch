import datetime as dt

import pytest

from lib import monitor_rules as mr

T = dt.datetime(2026, 12, 20, 12, 0, tzinfo=dt.timezone.utc)


# ---- B1: coverage rows ----
def test_live_coverage_below_floor_with_enough_rows_is_significant():
    rows = mr.coverage_rows(T, [("2026-12-19", 120, 200), ("2026-12-20", 100, 200)], floor_pct=70, min_rows=200)
    main = rows[0]
    assert (main["check_type"], main["metric_name"]) == ("coverage", "coverage_live")
    assert main["severity"] == "significant" and main["value"] == pytest.approx(0.55)


def test_live_coverage_exactly_at_floor_is_not_significant():
    rows = mr.coverage_rows(T, [("2026-12-20", 140, 200)])
    assert rows[0]["severity"] == "none"


def test_live_coverage_199_rows_is_insufficient_data_even_if_zero_covered():
    rows = mr.coverage_rows(T, [("2026-12-20", 0, 199)])
    assert rows[0]["severity"] == "insufficient_data" and rows[0]["value"] is None


def test_live_coverage_200_rows_counts():
    assert mr.coverage_rows(T, [("2026-12-20", 0, 200)])[0]["severity"] == "significant"


def test_no_rows_at_all_still_writes_an_insufficient_data_row():
    rows = mr.coverage_rows(T, [])
    assert len(rows) == 1 and rows[0]["severity"] == "insufficient_data"


def test_per_day_rows_never_alert_on_their_own():
    rows = mr.coverage_rows(T, [("2026-12-19", 10, 300), ("2026-12-20", 150, 300)])
    days = [r for r in rows if r["metric_name"].startswith("coverage_day:")]
    assert [r["metric_name"] for r in days] == ["coverage_day:2026-12-19", "coverage_day:2026-12-20"]
    assert days[0]["severity"] == "info"          # 3 % on one day: visible, but not an alert
    assert all(r["severity"] != "significant" for r in days)
    assert days[0]["value"] == pytest.approx(10 / 300)


def test_per_day_with_few_rows_is_insufficient_data():
    rows = mr.coverage_rows(T, [("2026-12-20", 1, 5)])
    assert rows[1]["severity"] == "insufficient_data"


def test_coverage_row_total_sums_the_days():
    rows = mr.coverage_rows(T, [("a", 50, 100), ("b", 50, 100)])
    assert rows[0]["value"] == pytest.approx(0.5) and "200" in rows[0]["detail"]


def test_replay_row_uses_stored_value_and_the_same_floor():
    ok = mr.replay_coverage_row(T, 0.7766, floor_pct=70, version=9)
    assert ok["severity"] == "none" and ok["metric_name"] == "coverage_replay"
    assert "v9" in ok["detail"] and "stored" in ok["detail"]
    assert mr.replay_coverage_row(T, 0.699, floor_pct=70, version=9)["severity"] == "significant"
    assert mr.replay_coverage_row(T, 0.70, floor_pct=70, version=9)["severity"] == "none"


def test_replay_row_without_a_stored_value_is_insufficient_data():
    for bad in (None, float("nan")):
        assert mr.replay_coverage_row(T, bad, version=9)["severity"] == "insufficient_data"


# ---- B3: volume check scales with the part of the day that has passed ----
def test_volume_at_midnight_run_is_not_a_false_alarm():
    r = mr.volume_row(T, today_n=0, median_n=1000, n_prior_days=7, day_fraction=0.0)
    assert r["severity"] == "insufficient_data"


def test_volume_compares_with_the_expected_part_of_the_day():
    # 6 h in (0.25): expected 250; 40 reports is 16 % of that -> low. 60 is 24 % -> fine.
    assert mr.volume_row(T, 40, 1000, 7, 0.25)["severity"] == "significant"
    assert mr.volume_row(T, 60, 1000, 7, 0.25)["severity"] == "none"


def test_volume_boundary_exactly_20_percent_is_not_low():
    assert mr.volume_row(T, 50, 1000, 7, 0.25)["severity"] == "none"


def test_volume_needs_three_prior_days_and_a_positive_median():
    assert mr.volume_row(T, 0, 1000, 2, 0.5)["severity"] == "insufficient_data"
    assert mr.volume_row(T, 0, 0, 7, 0.5)["severity"] == "insufficient_data"


def test_day_fraction():
    assert mr.day_fraction(dt.datetime(2026, 12, 20, 6, 0, tzinfo=dt.timezone.utc)) == 0.25
    assert mr.day_fraction(dt.datetime(2026, 12, 20, 0, 0, tzinfo=dt.timezone.utc)) == 0.0


# ---- B3: a skipped check writes an insufficient_data row ----
def test_skip_row_shape():
    r = mr.skip_row(T, "feature_drift", "all_features", "reference 10 rows, comparison 0 rows (need >= 200 each)")
    assert r == {"checked_at": T, "check_type": "feature_drift", "metric_name": "all_features", "value": None,
                 "severity": "insufficient_data", "detail": "reference 10 rows, comparison 0 rows (need >= 200 each)"}


# ---- B3: performance check guards a bad registered MAE ----
def test_performance_row_regression_and_guards():
    r = mr.performance_row(T, rolling_mae=1.5, registered_mae=1.0, n=50, min_n=20, regression_pct=20.0, window_days=7)
    assert r["severity"] == "significant"
    assert mr.performance_row(T, 1.2, 1.0, 50, 20, 20.0, 7)["severity"] == "none"      # exactly +20 %
    assert mr.performance_row(T, 1.2, 1.0, 19, 20, 20.0, 7)["severity"] == "insufficient_data"
    for bad in (float("nan"), 0.0, -1.0, None):
        assert mr.performance_row(T, 1.2, bad, 50, 20, 20.0, 7)["severity"] == "insufficient_data"
    assert mr.performance_row(T, None, 1.0, 50, 20, 20.0, 7)["severity"] == "insufficient_data"


# ---- B3: drift rows with NaN PSI are insufficient data, not 'unknown' ----
def test_drift_row_nan_is_insufficient_data():
    r = mr.drift_row(T, "speed_kt", float("nan"), 500, 300)
    assert r["severity"] == "insufficient_data" and r["value"] is None
    assert mr.drift_row(T, "speed_kt", 0.3, 500, 300)["severity"] == "significant"
    assert mr.drift_row(T, "speed_kt", 0.05, 500, 300)["severity"] == "none"


# ---- wiring: the notebook calls the pure rules (source-text pin, like score_eta) ----
def test_monitor_notebook_is_wired_to_the_rules():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "src" / "monitor.py").read_text()
    for needle in ("mr.coverage_rows(", "mr.replay_coverage_row(", "mr.volume_row(", "mr.performance_row(",
                   "mr.drift_row(", "mr.skip_row(", "covered IS NOT NULL", "model_version = {champion_version}",
                   "COVERAGE_FLOOR_PCT", "MIN_COVERAGE_ROWS", "HEALTH_SCHEMA"):
        assert needle in src, needle
    assert "psi_severity" not in src      # severity now comes from mr.drift_row


def test_boundaries_day_rows_prior_days_and_exact_regression():
    assert mr.coverage_rows(T, [("d", 10, 20)])[1]["severity"] == "info"                  # exactly 20 rows counts
    assert mr.coverage_rows(T, [("d", 10, 19)])[1]["severity"] == "insufficient_data"
    assert mr.volume_row(T, 500, 1000, 3, 0.5)["severity"] == "none"                      # exactly 3 prior days counts
    assert mr.performance_row(T, 6.0, 5.0, 50, 20, 20.0, 7)["severity"] == "none"        # exactly +20.0 %
