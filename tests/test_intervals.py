import numpy as np
import pytest

from lib import intervals as iv
from lib.intervals import DayResult


def test_halfwidth_is_the_ceil_n_plus_1_q_th_error():
    e = np.arange(1, 11)                         # 1..10, n=10, ceil(11*0.8)=9 -> 9
    assert iv.halfwidth(e) == 9
    assert iv.halfwidth([5.0]) == 5.0            # k capped at n
    with pytest.raises(ValueError):
        iv.halfwidth([])


def test_band_index_edges():
    assert list(iv.band_index([0, 4.99, 5, 9.99, 10, 19.9, 20, 99])) == [0, 0, 1, 1, 2, 2, 3, 3]


def test_band_halfwidths_fall_back_to_global_for_a_thin_band():
    pred = np.r_[np.full(300, 3.0), np.full(10, 30.0)]
    err = np.r_[np.full(300, 1.0), np.full(10, 9.0)]
    hw = iv.band_halfwidths(pred, err, min_rows=200)
    assert hw[0] == 1.0 and hw[3] == iv.halfwidth(err) and hw[1] == hw[2] == iv.halfwidth(err)


def test_make_range_constant_banded_and_clipped_at_zero():
    lo, hi = iv.make_range([2.0, 12.0], 3.0)
    assert list(lo) == [0.0, 9.0] and list(hi) == [5.0, 15.0]
    lo, hi = iv.make_range([2.0, 12.0], [1.0, 1.0, 2.0, 4.0])
    assert list(lo) == [1.0, 10.0] and list(hi) == [3.0, 14.0]


def test_coverage_counts_the_boundary_as_inside():
    assert iv.coverage([1, 2, 3, 4], [1, 2, 3, 5], [1, 2, 3, 6]) == 0.75
    assert iv.mean_width([0, 1], [2, 5]) == 3.0


def test_a_range_made_from_its_own_errors_reaches_the_target():
    rng = np.random.default_rng(0)
    pred = rng.uniform(1, 30, 20000)
    y = pred + rng.normal(0, 1 + pred / 10)
    ae = np.abs(pred - y)
    lo, hi = iv.make_range(pred, iv.band_halfwidths(pred, ae))
    assert 0.78 <= iv.coverage(y, lo, hi) <= 0.83


def test_day_folds_cover_every_day_once_and_are_reproducible():
    days = [f"{y}-{m:02d}-01" for y in (2023, 2024, 2025, 2026) for m in range(1, 9)][:30]
    f = iv.day_folds(days)
    assert sorted(d for fold in f for d in fold) == sorted(days)
    assert {len(x) for x in f} == {6} and iv.day_folds(days) == f
    assert iv.day_folds(days, seed=7) != f


def _rs(cov, width, n=1000, days=8):
    return [DayResult(f"d{i}", n, cov, width) for i in range(days)]


def test_judge_ships_the_narrower_calibrated_winner():
    ship, text = iv.judge({"N": _rs(0.80, 10.0), "C": _rs(0.80, 8.0), "Q": _rs(0.80, 7.0)})
    assert ship == "Q" and "beats N" in text


def test_judge_ships_n_when_nothing_is_10_percent_narrower_or_calibrated():
    ship, _ = iv.judge({"N": _rs(0.80, 10.0), "C": _rs(0.80, 9.5), "Q": _rs(0.60, 5.0)})
    assert ship == "N"


def test_judge_boundaries_pooled_coverage_and_per_day_count():
    assert iv.calibrated(_rs(0.77, 1)) and iv.calibrated(_rs(0.83, 1))
    assert not iv.calibrated(_rs(0.7699, 1)) and not iv.calibrated(_rs(0.8301, 1))
    ok = [DayResult(f"d{i}", 1000, 0.80, 1) for i in range(6)] + [DayResult(f"e{i}", 1000, 0.699, 1) for i in range(2)]
    # 6 days in range but pooled = 0.7743 -> inside; two days out is allowed
    assert iv.calibrated(ok)
    five = [DayResult(f"d{i}", 1000, 0.80, 1) for i in range(5)] + [DayResult(f"e{i}", 1000, 0.85, 1) for i in range(0)] \
        + [DayResult(f"f{i}", 1000, 0.95, 1) for i in range(3)]
    assert not iv.calibrated(five)               # only 5 days in 0.70-0.90


def test_judge_narrower_boundary_is_10_percent_on_6_of_8():
    n = _rs(0.80, 10.0)
    six = [DayResult(f"d{i}", 1000, 0.80, 9.0 if i < 6 else 9.5) for i in range(8)]
    five = [DayResult(f"d{i}", 1000, 0.80, 9.0 if i < 5 else 9.5) for i in range(8)]
    assert iv.beats_n(six, n) and not iv.beats_n(five, n)


def test_judge_flags_a_drifting_n_and_rejects_mismatched_days():
    _, text = iv.judge({"N": _rs(0.60, 10.0), "C": _rs(0.60, 9.0), "Q": _rs(0.60, 9.0)})
    assert "drifts" in text
    with pytest.raises(ValueError):
        iv.judge({"N": _rs(0.8, 1, days=8), "C": _rs(0.8, 1, days=7), "Q": _rs(0.8, 1, days=8)})
