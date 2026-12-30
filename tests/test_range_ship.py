import numpy as np
import pytest

from lib import range_ship as rs


def test_pick_halfwidth_uses_only_the_exact_version():
    rows = [{"model_version": 8, "halfwidth_min": 1.5}, {"model_version": 9, "halfwidth_min": 2.0}]
    assert rs.pick_halfwidth(rows, 9) == 2.0
    assert rs.pick_halfwidth(rows, 10) is None          # no neighbour's width
    assert rs.pick_halfwidth([], 9) is None


def test_pick_halfwidth_rejects_bad_rows():
    with pytest.raises(ValueError):
        rs.pick_halfwidth([{"model_version": 9, "halfwidth_min": 2.0}] * 2, 9)
    for bad in (0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            rs.pick_halfwidth([{"model_version": 9, "halfwidth_min": bad}], 9)


def test_range_for_clips_at_zero_and_returns_the_width_used():
    lo, hi, h = rs.range_for([1.0, 13.0], 2.0)
    assert list(lo) == [0.0, 11.0] and list(hi) == [3.0, 15.0] and list(h) == [2.0, 2.0]


def test_range_for_without_a_width_gives_no_range():
    assert rs.range_for([1.0, 13.0], None) == (None, None, None)


def test_covered_flags_boundary_is_inside_and_missing_width_is_never_covered():
    err = [-2.0, 2.0, 2.01, 0.0, 1.0]
    half = [2.0, 2.0, 2.0, np.nan, 2.0]
    assert list(rs.covered_flags(err, half)) == [True, True, False, False, True]


def test_coverage_row_too_few_rows_is_insufficient_not_ok():
    r = rs.coverage_row(199, 199)
    assert r["severity"] == "insufficient_data" and r["value"] is None
    assert rs.coverage_row(0, 0)["severity"] == "insufficient_data"


def test_coverage_row_floor_is_exact_integer_compare():
    assert rs.coverage_row(140, 200)["severity"] == "none"           # exactly 70 %
    assert rs.coverage_row(139, 200)["severity"] == "significant"    # 69.5 %
    assert rs.coverage_row(1399, 1999)["severity"] == "significant"  # 69.98 % must not round up
    assert rs.coverage_row(200, 200)["value"] == 1.0


def test_coverage_row_rejects_impossible_counts():
    with pytest.raises(ValueError):
        rs.coverage_row(201, 200)
    with pytest.raises(ValueError):
        rs.coverage_row(-1, 200)


def test_unseen_days_and_check_unseen():
    assert rs.unseen_days(["a", "b", "c"], ["b"]) == ["a", "c"]
    assert rs.check_unseen(["a", "c"], ["b"]) == ["a", "c"]
    with pytest.raises(ValueError, match="'b'"):
        rs.check_unseen(["a", "b"], ["b", "z"])


def test_coverage_row_value_is_the_exact_share():
    assert rs.coverage_row(143, 200)["value"] == 0.715


import pandas as pd  # noqa: E402


def test_seen_split_by_ingest_time_strict():
    t = pd.Timestamp
    seen, unseen = rs.seen_split({"a": t("2026-09-07"), "b": t("2026-12-10"), "c": t("2026-09-18 00:17")},
                                 t("2026-09-18 00:17"))
    assert seen == ["a", "c"] and unseen == ["b"]       # equal time counts as seen (safe side)


def test_split_unseen_newest_check_older_calibrate():
    cal, chk = rs.split_unseen(["d5", "d1", "d3", "d2", "d4"], 2)
    assert cal == ["d1", "d2", "d3"] and chk == ["d4", "d5"]
    with pytest.raises(ValueError):
        rs.split_unseen(["a", "b"], 2)
    with pytest.raises(ValueError):
        rs.split_unseen(["a", "b", "c"], 0)


class _Shift:                                   # predicts truth + a fixed bias, so errors are known exactly
    def __init__(self, bias):
        self.bias = bias

    def predict(self, X):
        return X["t"].to_numpy(dtype=float) + self.bias


def _frame(day, errs):
    t = np.full(len(errs), 10.0)
    return pd.DataFrame({"obs_date": day, "t": t, "y": t - np.asarray(errs)})   # model gives t+bias; y set per row


def test_calibrate_halfwidth_and_check_coverage():
    # model predicts t; y = t - e, so abs error = |e|. calibration errors 1..10 -> n=10, k=ceil(11*0.8)=9 -> half 9
    cal = _frame("c1", list(range(1, 11)))
    chk = _frame("k1", [0, 5, 9, 9.5])                    # inside half=9: 0, 5, 9 yes; 9.5 no
    out = rs.calibrate(pd.concat([cal, chk]), ["t"], "y", _Shift(0.0), ["c1"], ["k1"])
    assert out["halfwidth_min"] == 9 and out["n_errors"] == 10
    assert out["check"][0]["covered"] == 3 and out["check_coverage"] == 0.75 and out["check_n"] == 4


def test_calibrate_refuses_shared_or_missing_days():
    df = pd.concat([_frame("a", [1, 2]), _frame("b", [1, 2])])
    with pytest.raises(ValueError, match="both"):
        rs.calibrate(df, ["t"], "y", _Shift(0.0), ["a"], ["a"])
    with pytest.raises(ValueError, match="no rows"):
        rs.calibrate(df, ["t"], "y", _Shift(0.0), ["a"], ["zzz"])


def test_calibrate_uses_the_range_clip_at_zero():
    # prediction 1.0 with half 9 -> lo clipped to 0; a true time of 0.5 is inside
    cal = pd.DataFrame({"obs_date": "c", "t": 10.0, "y": 10.0 - np.arange(1, 11)})
    chk = pd.DataFrame({"obs_date": "k", "t": [1.0], "y": [0.5]})
    out = rs.calibrate(pd.concat([cal, chk]), ["t"], "y", _Shift(0.0), ["c"], ["k"])
    assert out["check"][0]["covered"] == 1


def test_covered_sql_text_matches_the_python_rule():
    sql = rs.covered_sql("p.error_min", "p.halfwidth_min")
    assert sql == ("CASE WHEN p.halfwidth_min IS NULL OR isnan(p.halfwidth_min) THEN NULL "
                   "ELSE abs(p.error_min) <= p.halfwidth_min END")
    assert "<=" in sql                                      # boundary counts as inside
    assert "IS NULL" in sql and "isnan(" in sql              # a missing or NaN width is NULL, never true


def test_score_eta_notebook_wires_the_range_helpers():
    """score_eta.py cannot run without Spark here, so pin the wiring in its source text."""
    from pathlib import Path
    src = Path(__file__).resolve().parents[1] / "src" / "score_eta.py"
    text = src.read_text()
    cols = ("eta_lo_min", "eta_hi_min", "halfwidth_min")
    out_cols = text.split("out_cols = [", 1)[1].split("]", 1)[0]
    assert all(c in out_cols for c in cols)                               # written to predictions
    assert "rs.pick_halfwidth(_widths, MODEL_VERSION)" in text            # exact version only
    assert "rs.range_for(score_pdf[\"predicted_eta_min\"], HALF_WIDTH)" in text
    assert "F.isnan(" in text                                              # NaN -> NULL before the write
    scored = text.split("CREATE OR REPLACE TABLE {STREAM}.predictions_scored", 1)[1]
    assert "p.eta_lo_min, p.eta_hi_min, p.halfwidth_min" in scored and "{COVERED_SQL}" in scored
    assert "rs.covered_sql(" in text


def test_coverage_health_rows_overall_and_per_day():
    per_day = {"2026-12-01": (150, 200), "2026-12-02": (100, 200)}      # 250/400 = 62.5 % < 70 %
    rows = rs.coverage_health_rows(per_day, "T")
    assert [r["metric_name"] for r in rows] == ["coverage", "coverage_2026-12-01", "coverage_2026-12-02"]
    assert rows[0]["severity"] == "significant" and rows[0]["value"] == 250 / 400
    assert rows[1]["severity"] == "none"                                  # 75 %
    assert rows[2]["severity"] == "moderate"                              # 50 %: a day alone never alerts
    assert all(r["check_type"] == "coverage" and r["checked_at"] == "T" for r in rows)


def test_coverage_health_rows_too_few_rows_is_insufficient_not_ok():
    rows = rs.coverage_health_rows({"2026-12-01": (50, 50)}, "T")
    assert rows[0]["severity"] == "insufficient_data" and np.isnan(rows[0]["value"])
    assert rows[1]["severity"] == "insufficient_data"


def test_coverage_health_rows_no_data_still_writes_an_overall_row():
    rows = rs.coverage_health_rows({}, "T")
    assert len(rows) == 1 and rows[0]["severity"] == "insufficient_data"


def test_coverage_health_rows_floor_is_exact_and_min_rows_boundary():
    ok = rs.coverage_health_rows({"d": (140, 200)}, "T")[0]               # exactly 70 %
    assert ok["severity"] == "none"
    low = rs.coverage_health_rows({"d": (139, 200)}, "T")[0]
    assert low["severity"] == "significant"
    assert rs.coverage_health_rows({"d": (0, 199)}, "T")[0]["severity"] == "insufficient_data"


def test_coverage_health_rows_days_come_out_in_date_order():
    rows = rs.coverage_health_rows({"2026-12-03": (1, 1), "2026-12-01": (1, 1)}, "T")
    assert [r["metric_name"] for r in rows[1:]] == ["coverage_2026-12-01", "coverage_2026-12-03"]


def test_replay_per_day_counts_inside_the_stored_width():
    df = pd.concat([_frame("k1", [0, 5, 9, 9.5]), _frame("k2", [1, 2])])    # half 9: 3 of 4 inside, 2 of 2
    out = rs.replay_per_day(df, ["t"], "y", _Shift(0.0), 9.0, ["k1", "k2"])
    assert out == {"k1": (3, 4), "k2": (2, 2)}


def test_replay_per_day_needs_a_width_and_every_day():
    df = _frame("k1", [1, 2])
    with pytest.raises(ValueError, match="half-width"):
        rs.replay_per_day(df, ["t"], "y", _Shift(0.0), None, ["k1"])
    with pytest.raises(ValueError, match="no rows"):
        rs.replay_per_day(df, ["t"], "y", _Shift(0.0), 9.0, ["zzz"])


def test_replay_per_day_clips_low_end_at_zero_and_feeds_the_health_rows():
    df = pd.DataFrame({"obs_date": "k", "t": [1.0], "y": [0.5]})            # pred 1.0, half 9 -> lo 0
    per_day = rs.replay_per_day(df, ["t"], "y", _Shift(0.0), 9.0, ["k"])
    assert per_day == {"k": (1, 1)}
    rows = rs.coverage_health_rows(per_day, "T", check="coverage_replay")
    assert rows[0]["check_type"] == "coverage_replay" and rows[0]["severity"] == "insufficient_data"
