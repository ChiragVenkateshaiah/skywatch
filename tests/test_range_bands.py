"""Range widths per band of predicted time to touchdown (docs/RANGE_BANDS_PLAN.md). Pure. Written before the code.

Why: a constant width covers 94 % of predictions 0-5 minutes out and 57 % of those 20+ minutes out (v9, replay, 2026-01 analysis). The earlier experiment
(docs/M1_UNCERTAINTY_PLAN.md step 3) judged pooled and per-day coverage and width, not coverage by predicted time; this is a new, separately stated goal.
"""
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from lib import intervals as iv
from lib import range_bands as rb
from lib import range_ship as rs


def hetero(n=40000, seed=0):
    """Predictions 0-40 min; the error scale grows with the prediction (0.9 at 2.5 min to 4 at 30 min): what v9 shows."""
    rng = np.random.default_rng(seed)
    pred = rng.uniform(0.5, 40, n)
    scale = 0.5 + 0.13 * pred
    y = pred + rng.normal(0, 1, n) * scale
    return pred, y, np.abs(pred - y)


# ---------------------------------------------------------------------------------------------------------------- the table
def test_band_table_has_one_row_per_frozen_band_with_labels_edges_counts_and_growing_widths():
    pred, y, err = hetero()
    t = rb.band_table(pred, err)
    assert [r["band"] for r in t] == [0, 1, 2, 3] and [r["label"] for r in t] == list(rb.LABELS)
    assert [(r["lo_edge"], r["hi_edge"]) for r in t] == [(None, 5.0), (5.0, 10.0), (10.0, 20.0), (20.0, None)]
    assert sum(r["n"] for r in t) == len(pred) and all(r["thin"] is False for r in t)
    w = [r["halfwidth_min"] for r in t]
    assert w == sorted(w) and w[0] < 1.3 and w[3] > 3.0 and rb.EDGES == iv.BAND_EDGES == (5.0, 10.0, 20.0)


def test_each_width_is_the_split_conformal_80_percent_width_of_its_own_band():
    pred, y, err = hetero()
    t = rb.band_table(pred, err)
    idx = iv.band_index(pred, rb.EDGES)
    for r in t:
        assert r["halfwidth_min"] == pytest.approx(iv.halfwidth(err[idx == r["band"]], 0.8))


def test_a_thin_band_uses_the_global_width_and_is_flagged_and_widths_never_fall_as_the_prediction_grows():
    pred, y, err = hetero(5000)
    keep = (pred < 20) | (np.arange(len(pred)) < 30)                       # only 30 rows left in the 20+ band
    t = rb.band_table(pred[keep], err[keep])
    assert t[3]["thin"] is True and t[3]["n"] == int((pred[keep] >= 20).sum()) < 200 and [r["thin"] for r in t[:3]] == [False] * 3
    w = [r["halfwidth_min"] for r in t]
    assert w[3] >= w[2]                                                    # the global width is below band 2's here; monotone repair keeps it from falling


def test_monotone_repair_lifts_a_band_that_would_otherwise_be_narrower_than_the_one_before():
    pred = np.concatenate([np.full(300, 2.0), np.full(300, 7.0), np.full(300, 15.0), np.full(300, 30.0)])
    err = np.concatenate([np.full(300, 0.5), np.full(300, 3.0), np.full(300, 1.0), np.full(300, 4.0)])    # band 2 is calmer than band 1
    w = [r["halfwidth_min"] for r in rb.band_table(pred, err)]
    assert w == [0.5, 3.0, 3.0, 4.0]


def test_bad_input_is_refused():
    with pytest.raises(ValueError):
        rb.band_table(np.array([1.0, 2.0]), np.array([1.0]))
    with pytest.raises(ValueError):
        rb.band_table(np.array([1.0]), np.array([-0.1]))                    # an absolute error cannot be negative
    with pytest.raises(ValueError):
        rb.band_table(np.array([]), np.array([]))


# ---------------------------------------------------------------------------------------------------- reading stored widths
def rows(version=14, widths=(0.9, 2.0, 2.8, 3.8), bad=None):
    out = [{"model_version": version, "band": b, "halfwidth_min": w} for b, w in enumerate(widths)]
    if bad:
        out[bad[0]]["halfwidth_min"] = bad[1]
    return out


def test_pick_band_widths_returns_the_versions_four_widths_in_band_order():
    mixed = rows(9, (9, 9, 9, 9)) + list(reversed(rows(14)))
    assert rb.pick_band_widths(mixed, 14) == [0.9, 2.0, 2.8, 3.8]


def test_a_version_without_a_complete_valid_set_gets_none_so_scoring_falls_back_to_the_constant():
    assert rb.pick_band_widths(rows(14), 9) is None and rb.pick_band_widths([], 14) is None
    assert rb.pick_band_widths(rows(14)[:3], 14) is None                                  # a band missing
    assert rb.pick_band_widths(rows(14) + rows(14)[:1], 14) is None                       # a duplicate
    for bad in (0.0, -1.0, float("nan"), None):
        assert rb.pick_band_widths(rows(14, bad=(2, bad)), 14) is None, bad
    assert rb.pick_band_widths(rows(14, widths=(0.9, 2.0, 1.0, 3.8)), 14) is None          # widths that fall with the prediction are not a valid set


# ------------------------------------------------------------------------------------------------------ making the range
def test_range_for_bands_uses_the_band_of_each_prediction_and_clips_the_low_end_at_zero():
    lo, hi, half = rb.range_for_bands([1.0, 7.0, 15.0, 30.0], [0.9, 2.0, 2.8, 3.8])
    assert list(half) == [0.9, 2.0, 2.8, 3.8] and list(hi) == [1.9, 9.0, 17.8, 33.8]
    assert list(lo) == pytest.approx([0.1, 5.0, 12.2, 26.2]) and rb.range_for_bands([0.5], [0.9])[0][0] == 0.0


def test_the_band_edges_belong_to_the_upper_band_as_in_the_frozen_bands():
    _, _, half = rb.range_for_bands([4.99, 5.0, 9.99, 10.0, 19.99, 20.0], [1, 2, 3, 4])
    assert list(half) == [1, 2, 2, 3, 3, 4]


def test_no_widths_means_no_range_never_an_invented_one():
    assert rb.range_for_bands([5.0], None) == (None, None, None)


def test_range_for_bands_matches_the_existing_banded_range_code():
    pred = np.linspace(0.1, 39, 200)
    lo, hi = iv.make_range(pred, [0.9, 2.0, 2.8, 3.8])
    a, b, _ = rb.range_for_bands(pred, [0.9, 2.0, 2.8, 3.8])
    assert np.allclose(a, lo) and np.allclose(b, hi)


# ---------------------------------------------------------------------------------------------- coverage and the proposed rule
def items(spec):
    return [{"band": i, "label": rb.LABELS[i], "n": n, "covered": c} for i, (n, c) in enumerate(spec)]


def test_band_coverage_counts_covered_rows_per_band():
    pred = np.array([1.0, 1.0, 7.0, 7.0, 15.0, 30.0])
    y = np.array([1.5, 5.0, 8.0, 8.5, 15.0, 40.0])
    out = rb.band_coverage(pred, y, [1.0, 1.0, 1.0, 1.0])
    assert [(r["n"], r["covered"]) for r in out] == [(2, 1), (2, 1), (1, 1), (1, 0)]      # 8.5 is 1.5 from 7: outside a width of 1


def test_acceptance_needs_every_judged_band_at_least_70_percent_and_the_overall_floor_over_coverage_is_reported_not_failed():
    ok = rb.accept_bands(items([(1000, 800), (1000, 820), (1000, 780), (1000, 760)]))
    assert ok["accepted"] is True and ok["overall"] == pytest.approx(0.79) and ok["reasons"] == [] and ok["wide"] == []
    over = rb.accept_bands(items([(1000, 940), (1000, 820), (1000, 780), (1000, 760)]))    # the constant's 94 % near touchdown: too wide, still safe
    assert over["accepted"] is True and over["wide"] == ["< 5 min"]
    under = rb.accept_bands(items([(1000, 800), (1000, 820), (1000, 780), (1000, 575)]))   # the constant's 57 % far out: unsafe
    assert under["accepted"] is False and any("20+ min" in r and "below" in r for r in under["reasons"])


def test_the_strict_variant_with_a_ceiling_also_fails_a_band_that_covers_too_much():
    strict = rb.accept_bands(items([(1000, 940), (1000, 820), (1000, 780), (1000, 760)]), band_ceil=90)
    assert strict["accepted"] is False and any("< 5 min" in r and "above 90" in r for r in strict["reasons"])
    assert rb.accept_bands(items([(1000, 900), (1000, 800), (1000, 800), (1000, 800)]), band_ceil=90)["accepted"] is True      # exactly 90 passes


def test_the_limits_are_integer_comparisons_inclusive_at_70_and_90():
    assert rb.accept_bands(items([(1000, 700), (1000, 900), (1000, 800), (1000, 800)]))["accepted"] is True
    assert rb.accept_bands(items([(1000, 699), (1000, 900), (1000, 800), (1000, 800)]))["accepted"] is False
    assert rb.accept_bands(items([(1000, 800), (1000, 900), (1000, 800), (1000, 800)]))["wide"] == []            # exactly 90 is not "wide"
    assert rb.accept_bands(items([(1000, 800), (1000, 901), (1000, 800), (1000, 800)]))["wide"] == ["5-10 min"]


def test_a_band_with_fewer_than_200_rows_is_reported_but_not_judged_and_no_judged_band_refuses():
    r = rb.accept_bands(items([(1000, 800), (1000, 800), (1000, 800), (50, 5)]))
    assert r["accepted"] is True and r["insufficient"] == ["20+ min"]
    none = rb.accept_bands(items([(50, 40), (50, 40), (50, 40), (50, 40)]))
    assert none["accepted"] is False and "no band" in " ".join(none["reasons"]).lower()


def test_the_overall_floor_still_applies_even_when_every_band_is_in_range():
    r = rb.accept_bands(items([(1000, 700), (1000, 700), (1000, 700), (1000, 700)]), overall_floor=75)
    assert r["accepted"] is False and any("overall" in x for x in r["reasons"])


def test_on_heteroscedastic_data_bands_pass_and_a_constant_width_fails_the_far_band():
    pred, y, err = hetero(60000, seed=1)
    fit, chk = slice(0, 30000), slice(30000, None)
    t = rb.band_table(pred[fit], err[fit])
    bands = [r["halfwidth_min"] for r in t]
    got = rb.accept_bands(rb.band_coverage(pred[chk], y[chk], bands))
    assert got["accepted"] is True and got["wide"] == []
    const = iv.halfwidth(err[fit], 0.8)
    bad = rb.accept_bands(rb.band_coverage(pred[chk], y[chk], [const] * 4))
    assert bad["accepted"] is False and any("20+ min" in r for r in bad["reasons"]) and "< 5 min" in bad["wide"]


# ------------------------------------------------------------ cross-fit returns what the bands need (and nothing existing changed)
def test_crossfit_result_also_carries_the_out_of_fold_predictions_and_errors_aligned():
    import test_crossfit_width as tc
    _, res, *_ = tc.run()
    assert len(res["oof_pred"]) == len(res["oof_abs_err"]) == res["n_errors"]
    assert np.all(np.asarray(res["oof_abs_err"]) >= 0) and res["halfwidth_min"] == pytest.approx(iv.halfwidth(res["oof_abs_err"], 0.8))
    assert {"halfwidth_min", "n_errors", "oof_mae", "per_day", "by_year", "check", "check_covered", "check_n", "check_coverage", "folds"} <= set(res)


def test_a_thin_band_gets_the_global_width_even_when_its_own_errors_say_otherwise():
    pred = np.concatenate([np.full(400, 2.0), np.full(400, 7.0), np.full(400, 15.0), np.full(30, 30.0)])
    err = np.concatenate([np.full(400, 0.5), np.full(400, 0.5), np.full(400, 0.5), np.full(30, 10.0)])     # the thin band's own errors are huge
    t = rb.band_table(pred, err)
    assert t[3]["thin"] is True and t[3]["halfwidth_min"] == pytest.approx(iv.halfwidth(err, 0.8)) and t[3]["halfwidth_min"] < 1.0


def test_stored_widths_must_each_be_finite_and_positive_even_when_they_do_not_fall():
    for band, bad in ((0, 0.0), (0, -1.0), (3, float("inf")), (3, float("nan"))):
        assert rb.pick_band_widths(rows(14, bad=(band, bad)), 14) is None, (band, bad)


def test_crossfit_out_of_fold_predictions_stay_paired_with_their_own_errors():
    import test_crossfit_width as tc
    df, res, *_ = tc.run()                                                     # the test model predicts x, the truth is x + noise
    noise_by_x = dict(zip(df["x"], df["noise"].abs()))
    assert all(abs(noise_by_x[p] - e) < 1e-9 for p, e in zip(res["oof_pred"], res["oof_abs_err"]))


def test_the_replay_check_counts_with_band_widths_when_given_a_list_so_bands_are_measured_by_their_own_range():
    import test_range_ship as tr
    # truth t with errors 0.8 and 1.5 at predicted times 2 and 30 (a _Shift model predicts truth + bias 0: errors come from y); build rows directly
    df = pd.DataFrame({"obs_date": ["d"] * 4, "t": [2.0, 2.0, 30.0, 30.0], "y": [2.0 + 0.8, 2.0 + 1.5, 30.0 + 2.5, 30.0 + 4.5]})
    const = rs.replay_per_day(df, ["t"], "y", tr._Shift(0.0), 1.0, ["d"])
    banded = rs.replay_per_day(df, ["t"], "y", tr._Shift(0.0), [1.0, 1.0, 3.0, 3.0], ["d"])
    assert const == {"d": (1, 4)} and banded == {"d": (2, 4)}                # the 30-minute rows: |2.5| inside 3, |4.5| outside; with 1.0 both outside


def test_the_replay_notebook_prefers_complete_band_widths_and_falls_back_to_the_constant():
    nb = (Path(__file__).resolve().parents[1] / "src" / "replay_coverage.py").read_text()
    assert "rb.pick_band_widths(" in nb and "rs.pick_halfwidth(widths, VERSION)" in nb
    assert re.search(r"WIDTH = BAND_WIDTHS if BAND_WIDTHS is not None else HALF", nb) and "rs.replay_per_day(pdf, list(ETA_FEATURES), ETA_TARGET, model, WIDTH, check_days)" in nb
