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
