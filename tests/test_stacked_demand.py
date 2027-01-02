"""Stacked Model 2 v2 building blocks (docs/STACKED_MODEL2_PLAN.md). Pure. Written before the code."""
import datetime as dt
import math

import numpy as np
import pandas as pd
import pytest

from lib import stacked_demand as sd
from lib import warning_rule as wr


# ------------------------------------------------------------------------------------------------------------- bin counts
def test_bin_counts_use_half_open_quarter_hours_and_ignore_outside_offsets():
    off = [0, 14.999, 15, 59.999, 60, -0.1, 30]
    assert list(sd.bin_counts(off)) == [2, 1, 1, 1]                     # 0 and 14.999 in bin 0; 15 in bin 1; 30 in bin 2; 59.999 in bin 3; 60 and -0.1 out


def test_bin_counts_can_weight_each_aircraft():
    assert list(sd.bin_counts([1, 2, 20], weights=[0.5, 0.25, 0.9])) == pytest.approx([0.75, 0.9, 0, 0])
    assert list(sd.bin_counts([])) == [0, 0, 0, 0]


def test_bin_counts_refuses_mismatched_weights():
    with pytest.raises(ValueError):
        sd.bin_counts([1, 2], weights=[1.0])


# ---------------------------------------------------------------------------------------------------- landing-chance cells
def test_cells_are_distance_by_altitude_bands_closed_on_the_right():
    assert sd.cell_of(25.0, 3000) == "d0a0" and sd.cell_of(25.01, 3000.5) == "d1a1"
    assert sd.cell_of(60.0, 6000) == "d1a1" and sd.cell_of(60.01, 12000) == "d2a2" and sd.cell_of(60.01, 12001) == "d2a3"
    assert sd.cell_of(0.0, -500) == "d0a0" and len(sd.CELLS) == 12 and sd.CELLS[0] == "d0a0" and sd.CELLS[-1] == "d2a3"


def test_cell_counts_times_rates_equals_weighted_bin_counts():
    off = np.array([1.0, 3.0, 16.0, 17.0, 40.0])
    dist = np.array([10.0, 30.0, 10.0, 90.0, 70.0]); alt = np.array([2000.0, 9000.0, 15000.0, 20000.0, 1000.0])
    rates = {c: (i + 1) / 20 for i, c in enumerate(sd.CELLS)}
    cc = sd.cell_counts(off, dist, alt)
    assert cc.shape == (4, 12)
    w = [rates[sd.cell_of(d, a)] for d, a in zip(dist, alt)]
    assert list(cc @ np.array([rates[c] for c in sd.CELLS])) == pytest.approx(list(sd.bin_counts(off, weights=w)))


def test_land_rates_exclude_days_and_fall_back_to_the_overall_rate_for_an_empty_cell():
    per_day = {"d1": {"d0a0": (8, 10), "d0a1": (1, 4)}, "d2": {"d0a0": (2, 10)}, "d3": {"d0a0": (5, 10), "d2a3": (3, 6)}}
    allr = sd.land_rates(per_day, exclude=set())
    assert allr["d0a0"] == pytest.approx(15 / 30) and allr["d2a3"] == pytest.approx(0.5) and allr["d0a1"] == pytest.approx(0.25)
    ex = sd.land_rates(per_day, exclude={"d1"})
    overall = (2 + 5 + 3) / (10 + 10 + 6)                                    # the kept days d2 and d3 only
    assert ex["d0a0"] == pytest.approx(7 / 20) and ex["d2a3"] == pytest.approx(0.5)
    assert ex["d0a1"] == pytest.approx(overall)                              # d0a1 had rows only on the excluded day: the overall rate of the kept days
    assert set(ex) == set(sd.CELLS) and all(0.0 <= v <= 1.0 for v in ex.values()) and ex["d1a3"] == pytest.approx(overall)
    with pytest.raises(ValueError):
        sd.land_rates(per_day, exclude={"d1", "d2", "d3"})                   # nothing left to estimate from


# ---------------------------------------------------------------------------------------------------------- climatology
def frames():
    a = np.full(96, np.nan); b = np.full(96, np.nan); c = np.full(96, np.nan)
    a[10], a[11] = 10.0, 4.0
    b[10], b[12] = 20.0, 8.0
    c[10] = 30.0
    return {dt.date(2026, 1, 5): (2, a), dt.date(2026, 1, 12): (2, b), dt.date(2026, 1, 6): (3, c)}


def test_profile_is_a_nan_skipping_mean_per_weekday_and_slot_with_an_all_days_fallback():
    p = sd.profile(frames(), use=list(frames()))
    assert p[(2, 10)] == pytest.approx(15.0) and p[(2, 11)] == pytest.approx(4.0) and p[(2, 12)] == pytest.approx(8.0)   # a missing bin is skipped, not zero
    assert p[(3, 10)] == pytest.approx(30.0) and p[("*", 10)] == pytest.approx(20.0)
    assert (2, 50) not in p and sd.clim_bins(p, 2, 9, 4) == [0.0, 15.0, 4.0, 8.0]      # a slot never seen is 0; the rest from (weekday, slot)


def test_clim_bins_fall_back_to_the_all_weekday_mean_and_wrap_is_not_done_past_midnight():
    p = sd.profile(frames(), use=list(frames()))
    assert sd.clim_bins(p, 5, 10, 1) == [20.0]                              # weekday 5 never seen: the '*' mean
    assert sd.clim_bins(p, 2, 94, 4) == [0.0, 0.0, 0.0, 0.0]


def test_excluding_a_day_changes_the_profile_and_the_excluded_day_is_not_used():
    f = frames()
    p = sd.profile(f, use=[dt.date(2026, 1, 12), dt.date(2026, 1, 6)])
    assert p[(2, 10)] == pytest.approx(20.0) and (2, 11) not in p


def test_nested_exclusion_never_lets_the_test_days_actuals_reach_a_training_days_features():
    """The leakage test the plan promises: a training day's features use a profile built without the test day and without itself."""
    f = frames(); test, train = dt.date(2026, 1, 12), dt.date(2026, 1, 5)
    use = [d for d in f if d not in (test, train)]
    before = sd.clim_bins(sd.profile(f, use=use), 2, 9, 4)
    f[test][1][10] = 999.0; f[test][1][11] = 999.0                           # change the test day's actuals
    after = sd.clim_bins(sd.profile(f, use=[d for d in f if d not in (test, train)]), 2, 9, 4)
    assert before == after


# ----------------------------------------------------------------------------------------------------------------- features
def test_feature_row_has_the_fixed_columns_in_order_for_one_issue_time_and_bin():
    cnt = {"raw": [1.0, 2.0, 3.0, 4.0], "alt": [1.0, 1.0, 2.0, 2.0], "prob": [0.5, 0.5, 0.5, 0.5]}
    r = sd.feature_row(slot=70, b=1, clim=[9, 8, 7, 6], counts=cnt, n_inbound=55)
    assert list(r) == sd.FEATURES and r["clim"] == 8 and r["feed_raw"] == 2.0 and r["feed_alt"] == 1.0 and r["feed_prob"] == 0.5
    assert r["b"] == 1 and r["n_inbound"] == 55 and r["alt_0"] == 1.0 and r["alt_3"] == 2.0 and r["raw_2"] == 3.0 and r["prob_1"] == 0.5
    assert r["hour_sin"] == pytest.approx(math.sin((70 * 15 / 60) / 24 * 2 * math.pi)) and r["hour_cos"] == pytest.approx(math.cos((70 * 15 / 60) / 24 * 2 * math.pi))


# ------------------------------------------------------------------------------------------------------------------ models
def synthetic(n=600, seed=0):
    rng = np.random.default_rng(seed)
    X = pd.DataFrame({c: 0.0 for c in sd.FEATURES}, index=range(n))
    clim = rng.uniform(2, 20, n); feed = rng.uniform(0, 25, n)
    X["clim"], X["feed_raw"], X["feed_alt"], X["feed_prob"] = clim, feed * 1.3, feed, feed * 0.7
    X["b"] = rng.integers(0, 4, n)
    y = 0.4 * clim + 0.6 * feed + rng.normal(0, 0.5, n)
    return X, np.clip(y, 0, None)


def test_ridge_stack_learns_a_blend_of_climatology_and_feed_per_bin_and_never_predicts_below_zero():
    X, y = synthetic()
    m = sd.RidgeStack().fit(X, y)
    p = m.predict(X)
    assert np.all(p >= 0) and np.mean(np.abs(p - y)) < 1.0
    Xz = X.copy(); Xz["clim"] = -50.0; Xz["feed_alt"] = -50.0; Xz["feed_raw"] = -50.0; Xz["feed_prob"] = -50.0
    assert np.all(m.predict(Xz) >= 0)


def test_ridge_stack_fits_one_model_per_horizon_bin():
    X, y = synthetic()
    m = sd.RidgeStack().fit(X, y)
    assert sorted(m.models) == [0, 1, 2, 3]
    Xb, yb = synthetic(800, seed=3)
    yb = np.where(Xb["b"] == 0, Xb["feed_alt"], Xb["clim"])                  # bin 0 follows the feed, the other bins follow the climatology
    mb = sd.RidgeStack().fit(Xb, yb)
    probe = Xb.iloc[:50].copy(); probe["clim"], probe["feed_alt"], probe["feed_raw"], probe["feed_prob"] = 5.0, 15.0, 15.0, 15.0
    p0 = mb.predict(probe.assign(b=0)); p2 = mb.predict(probe.assign(b=2))
    assert np.mean(p0) > 12 and np.mean(p2) < 9                              # the bin-0 model weights the feed, the bin-2 model the climatology


def test_lgb_stack_is_deterministic_non_negative_and_uses_the_pre_set_parameters():
    X, y = synthetic(800)
    a, b = sd.LgbStack().fit(X, y), sd.LgbStack().fit(X, y)
    assert np.allclose(a.predict(X), b.predict(X)) and np.all(a.predict(X) >= 0)
    assert sd.LGB_PARAMS == {"objective": "poisson", "n_estimators": 200, "learning_rate": 0.05, "num_leaves": 8, "min_child_samples": 50, "random_state": 1,
                             "verbose": -1, "n_jobs": 1}
    assert np.mean(np.abs(a.predict(X) - y)) < 2.0


def test_models_refuse_a_frame_with_the_wrong_columns():
    X, y = synthetic()
    for cls in (sd.RidgeStack, sd.LgbStack):
        m = cls().fit(X, y)
        with pytest.raises(ValueError):
            m.predict(X.drop(columns=["clim"]))
        with pytest.raises(ValueError):
            cls().fit(X[list(reversed(sd.FEATURES))].rename(columns={"clim": "x"}), y)


# ------------------------------------------------------------------------------------------------------- the rule's input
def test_spread_matches_the_served_climatology_and_runs_feed_the_frozen_rule():
    assert sd.q90(20.0) == pytest.approx(20.0 + 1.2815515655446004 * math.sqrt(20.0)) and sd.q90(0.2) == pytest.approx(0.2 + 1.2815515655446004)
    T = dt.datetime(2026, 12, 1, 19, 0)
    run = sd.to_run(T, [23.0, 24.0, 5.0, 5.0])
    assert run["scored_at"] == T and [b["bin_start"] for b in run["bins"]] == [T + dt.timedelta(minutes=15 * i) for i in range(4)]
    assert wr.evaluate(run, T, 90)["state"] == wr.WARN                      # 2 bins above 22.5
    assert wr.evaluate(sd.to_run(T, [23.0, 5.0, 5.0, 5.0]), T, 90)["state"] == wr.WATCH


def test_cell_counts_put_an_offset_exactly_on_a_bin_edge_in_the_later_bin_like_bin_counts():
    off = np.array([0.0, 15.0, 30.0, 45.0, 60.0]); dist = np.full(5, 10.0); alt = np.full(5, 2000.0)
    cc = sd.cell_counts(off, dist, alt)
    assert list(cc.sum(axis=1)) == [1, 1, 1, 1] and list(cc.sum(axis=1)) == list(sd.bin_counts(off))        # 60 is outside the hour


def test_the_climatology_does_not_wrap_past_midnight_even_when_the_early_slots_have_values():
    f = {dt.date(2026, 1, 5): (2, np.array([7.0, 9.0] + [np.nan] * 94))}                                      # values at slots 0 and 1
    p = sd.profile(f, use=list(f))
    assert sd.clim_bins(p, 2, 94, 4) == [0.0, 0.0, 0.0, 0.0] and sd.clim_bins(p, 2, 0, 2) == [7.0, 9.0]


def test_the_ridge_penalty_is_the_one_fixed_in_advance():
    X, y = synthetic()
    assert sd.RIDGE_ALPHA == 1.0 and all(m.alpha == 1.0 for m in sd.RidgeStack().fit(X, y).models.values())
