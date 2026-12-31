"""Cross-fitted range width (docs/RANGE_WIDTH_PLAN.md sections 3 and 8). Pure: fit and predict are injected."""
import numpy as np
import pandas as pd
import pytest

from lib import intervals as iv
from lib import range_ship as rs

TEST_DAY = "2026-09-01"
USABLE = [f"2025-{m:02d}-10" for m in range(1, 7)] + [f"2026-{m:02d}-10" for m in range(1, 7)] + [TEST_DAY]
THIN = ["2025-07-04", "2026-07-04"]
FEATS = ["x"]
N_PER_DAY = 12


def make_df(seed=0):
    rng = np.random.RandomState(seed)
    rows = []
    for d in sorted(USABLE + THIN):
        x = rng.uniform(1, 30, N_PER_DAY)
        noise = rng.normal(0, 1.5, N_PER_DAY) + (100.0 if d in THIN else 0.0)   # thin days: huge errors
        rows += [{"obs_date": d, "x": a, "y": a + e, "noise": e} for a, e in zip(x, noise)]
    return pd.DataFrame(rows).reset_index(drop=True)


class Spy:
    """A 'model' that predicts x + bias and records which row labels it was asked about."""
    def __init__(self, bias=0.0, log=None):
        self.bias, self.log = bias, log

    def predict(self, X):
        if self.log is not None:
            self.log.extend(X.index.tolist())
        return X["x"].to_numpy() + self.bias


def run(df=None, **kw):
    df = make_df() if df is None else df
    trained, predicted = [], []

    def fit_fn(train):
        trained.append(train)
        return Spy(0.0, predicted)

    final_log = []
    final = kw.pop("final_model", Spy(0.0, final_log))
    res = rs.crossfit_width(df, FEATS, "y", fit_fn, final, USABLE, TEST_DAY, **kw)
    return df, res, trained, predicted, final_log


def usable_pool():
    return sorted(d for d in USABLE if d != TEST_DAY)


def test_test_day_is_in_no_fold_and_no_training_set():
    df, res, trained, _, _ = run()
    assert TEST_DAY not in {d for f in res["folds"] for d in f}
    assert len(trained) == 5
    for t in trained:
        assert TEST_DAY not in set(t["obs_date"])


def test_thin_days_train_every_fold_but_never_enter_the_errors():
    df, res, trained, _, _ = run()
    for t in trained:
        assert set(THIN) <= set(t["obs_date"])                       # like v14: thin days train
    n_usable_rows = N_PER_DAY * len(usable_pool())
    assert res["n_errors"] == n_usable_rows
    assert not set(THIN) & {r["day"] for r in res["per_day"]}
    assert res["halfwidth_min"] < 50                                  # a thin day's error (about 100) is not in the set


def test_folds_train_on_all_other_days_and_hold_out_their_own():
    df, res, trained, _, _ = run()
    for held, t in zip(res["folds"], trained):
        assert not set(held) & set(t["obs_date"])
        want = set(df.obs_date) - set(held) - {TEST_DAY}
        assert set(t["obs_date"]) == want


def test_every_usable_non_test_day_is_predicted_exactly_once_out_of_fold():
    df, res, _, predicted, final_log = run()
    expect = sorted(df.index[df.obs_date.isin(usable_pool())])
    assert sorted(predicted) == expect                                # once each: no repeat, none missing
    assert sorted(d for f in res["folds"] for d in f) == usable_pool()
    assert not set(predicted) & set(df.index[df.obs_date == TEST_DAY])    # fold models never see the test day


@pytest.mark.parametrize("data_seed", [0, 1, 2, 3, 4, 5])      # several data sets: a lucky tie cannot hide a wrong rule
def test_width_is_halfwidth_of_the_pooled_out_of_fold_errors(data_seed):
    df, res, *_ = run(make_df(data_seed))
    errs = np.abs(df[df.obs_date.isin(usable_pool())].noise.to_numpy())   # identity model: error = noise
    assert res["halfwidth_min"] == pytest.approx(iv.halfwidth(errs, 0.80), abs=1e-9)   # y - x float noise only
    assert res["n_errors"] == errs.size


def test_the_check_uses_the_final_model_not_a_fold_model():
    df = make_df()
    final = Spy(bias=0.0)
    biased = Spy(bias=1000.0)                                         # a final model that is far off covers nothing
    _, res_ok, *_ = run(df, final_model=final)
    _, res_bad, *_ = run(df, final_model=biased)
    assert res_ok["halfwidth_min"] == res_bad["halfwidth_min"]        # the width does not depend on the final model
    assert res_bad["check_covered"] == 0 and res_bad["check_coverage"] == 0.0
    t = df[df.obs_date == TEST_DAY]
    h = res_ok["halfwidth_min"]
    assert res_ok["check_covered"] == int((np.abs(t.noise.to_numpy()) <= h).sum())
    assert res_ok["check"]["day"] == TEST_DAY and res_ok["check_n"] == N_PER_DAY


def test_the_final_model_predicts_only_the_test_day():
    df, _, _, _, final_log = run()
    assert sorted(final_log) == sorted(df.index[df.obs_date == TEST_DAY])


def test_per_day_and_by_year_coverage_match_a_manual_count():
    df, res, *_ = run()
    h = res["halfwidth_min"]
    for r in res["per_day"]:
        d = df[df.obs_date == r["day"]]
        c = int((np.abs(d.noise.to_numpy()) <= h).sum())
        assert (r["n"], r["covered"]) == (len(d), c) and r["coverage"] == c / len(d)
    for y, r in res["by_year"].items():
        d = df[df.obs_date.str[:4].eq(y) & df.obs_date.isin(usable_pool())]
        assert r["n"] == len(d) and r["covered"] == int((np.abs(d.noise.to_numpy()) <= h).sum())
    assert set(res["by_year"]) == {"2025", "2026"}


def test_deterministic_for_a_fixed_seed_and_the_seed_matters():
    _, a, *_ = run()
    _, b, *_ = run()
    assert a == b
    assert a["folds"] == iv.day_folds(usable_pool(), 5, 42)           # the frozen default
    _, c, *_ = run(seed=7)
    assert c["folds"] == iv.day_folds(usable_pool(), 5, 7) and c["folds"] != a["folds"]


def test_a_test_day_listed_as_usable_is_still_excluded_from_the_errors():
    df, res, *_ = run()
    assert TEST_DAY not in {r["day"] for r in res["per_day"]}


def test_accept_width_floor_is_an_integer_comparison():
    assert rs.accept_width(7, 10) is True                             # exactly 70 % accepts
    assert rs.accept_width(6, 10) is False
    assert rs.accept_width(70, 100) and not rs.accept_width(69, 100)
    assert not rs.accept_width(699, 1000)                             # 69.9 % never rounds up
    assert rs.accept_width(700, 1000)
    assert rs.accept_width(5, 10, floor_pct=50) and not rs.accept_width(4, 10, floor_pct=50)
    with pytest.raises(ValueError):
        rs.accept_width(1, 0)
    with pytest.raises(ValueError):
        rs.accept_width(0, 0)                                          # no check rows is never an accept
    with pytest.raises(ValueError):
        rs.accept_width(11, 10)
    with pytest.raises(ValueError):
        rs.accept_width(-1, 10)


def test_end_to_end_boundary_exactly_70_percent_on_the_check_day():
    df = make_df()
    df = df.drop(df.index[df.obs_date == TEST_DAY][10:]).reset_index(drop=True)   # a 10-row check day
    base = run(df)[1]["halfwidth_min"]
    t = df[df.obs_date == TEST_DAY]

    class Final:
        def __init__(self, n_in):
            self.n_in = n_in

        def predict(self, X):
            p = X["x"].to_numpy().copy()
            y = t.y.to_numpy()
            p[: self.n_in] = y[: self.n_in]                              # exactly on the target: covered
            p[self.n_in:] = y[self.n_in:] + base + 1.0                   # outside the range
            return p

    n = len(t)
    assert n == 10
    for n_in, want in [(7, True), (6, False)]:                        # 7/10 = exactly 70 % accepts, 6/10 does not
        r = run(df, final_model=Final(n_in))[1]
        assert (r["check_covered"], r["check_n"]) == (n_in, n)
        assert rs.accept_width(r["check_covered"], r["check_n"]) is want


def test_bad_inputs_are_named_errors():
    df = make_df()
    with pytest.raises(ValueError, match="test day"):
        rs.crossfit_width(df[df.obs_date != TEST_DAY], FEATS, "y", lambda t: Spy(), Spy(), USABLE, TEST_DAY)
    with pytest.raises(ValueError, match="no rows"):
        rs.crossfit_width(df[df.obs_date != USABLE[0]], FEATS, "y", lambda t: Spy(), Spy(), USABLE, TEST_DAY)
    with pytest.raises(ValueError, match="folds"):
        rs.crossfit_width(df, FEATS, "y", lambda t: Spy(), Spy(), USABLE[:3] + [TEST_DAY], TEST_DAY)


# ---- the day-quality guard -----------------------------------------------------------------------

def quality(df, thin=THIN):
    c = df.groupby("obs_date").size()
    return pd.DataFrame({"day": c.index, "training_rows": c.to_numpy(), "usable": [d not in thin for d in c.index]})


def counted(df):
    """The days the quality table must contain (a fresh `dq.day_counts_sql` recount with the 20-touchdown cut) and their training rows."""
    return df.groupby("obs_date").size().to_dict()


SPILL = {"2024-01-31": 23, "2024-02-29": 34, "2025-03-31": 20}      # month-end spill-over days: in the frame, not in the table


def test_check_day_quality_returns_usable_days_when_fresh():
    df = make_df()
    c = counted(df)
    assert rs.check_day_quality(quality(df), c, c, TEST_DAY) == sorted(USABLE)


def test_spill_over_days_in_the_frame_but_not_in_the_table_are_tolerated():
    # real shape, measured 2026-12-30: the frame had 91 days, gold_day_quality 44; the 47 others are month-end spill-over days with 15 to 34 rows
    df = make_df()
    c = counted(df)
    assert rs.check_day_quality(quality(df), c, {**c, **SPILL}, TEST_DAY) == sorted(USABLE)


def test_check_day_quality_refuses_missing_stale_or_empty():
    df = make_df()
    c = counted(df)
    with pytest.raises(rs.DayQualityError, match="empty"):
        rs.check_day_quality(quality(df).iloc[0:0], c, c, TEST_DAY)
    with pytest.raises(rs.DayQualityError, match="stale"):                    # a counted day the table has not classified
        rs.check_day_quality(quality(df).iloc[1:], c, c, TEST_DAY)
    short = {d: n for d, n in c.items() if d != "2026-01-10"}
    with pytest.raises(rs.DayQualityError, match="stale"):                    # the table has a day that is no longer counted
        rs.check_day_quality(quality(df), short, {**short, **SPILL}, TEST_DAY)
    q = quality(df)
    q.loc[3, "training_rows"] += 1
    with pytest.raises(rs.DayQualityError, match="stale"):                    # counts moved since classification
        rs.check_day_quality(q, c, c, TEST_DAY)
    with pytest.raises(rs.DayQualityError, match="disagree"):                 # the frame is not the data the table counted
        rs.check_day_quality(quality(df), c, {**c, "2026-01-10": c["2026-01-10"] - 1}, TEST_DAY)
    with pytest.raises(rs.DayQualityError, match="disagree"):                 # the frame has MORE rows than the recount
        rs.check_day_quality(quality(df), c, {**c, "2026-01-10": c["2026-01-10"] + 1}, TEST_DAY)
    with pytest.raises(rs.DayQualityError, match="disagree"):                 # a counted day is missing from the frame
        rs.check_day_quality(quality(df), c, {d: n for d, n in c.items() if d != "2026-01-10"}, TEST_DAY)
    with pytest.raises(rs.DayQualityError, match="test day"):
        rs.check_day_quality(quality(df), c, c, "2030-01-01")
    q = quality(df)
    q.loc[q.day == TEST_DAY, "usable"] = False
    with pytest.raises(rs.DayQualityError, match="test day"):                 # the check day itself must be a good day
        rs.check_day_quality(q, c, c, TEST_DAY)


def test_a_spill_over_day_is_never_in_the_usable_pool_but_stays_in_training_data():
    df = make_df()
    c = counted(df)
    frame = pd.concat([df, pd.DataFrame([{"obs_date": d, "x": 1.0, "y": 1.0, "noise": 0.0} for d, n in SPILL.items() for _ in range(n)])],
                      ignore_index=True)
    usable = rs.check_day_quality(quality(df), c, frame.groupby("obs_date").size().to_dict(), TEST_DAY)
    assert not set(usable) & set(SPILL)
    trained = []
    rs.crossfit_width(frame, FEATS, "y", lambda t: (trained.append(t), Spy(0.0))[1], Spy(0.0), usable, TEST_DAY)
    assert all(set(SPILL) <= set(t["obs_date"]) for t in trained)               # spill days train every fold, never held out
