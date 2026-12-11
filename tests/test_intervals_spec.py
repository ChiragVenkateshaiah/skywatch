"""The intervals spec, the cross-fit logic (with a small NumPy model) and the roll-up to the verdict."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from lib import intervals as iv
from lib.intervals_fit import run_seed

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "experiments" / "m1_intervals.yml"


def test_spec_days_match_the_learning_curve_and_thin_days_are_absent():
    s = iv.load_spec(SPEC)
    lc = yaml.safe_load((ROOT / "experiments" / "m1_learning_curve.yml").read_text())
    assert s.test == sorted(str(d) for d in lc["folds"]["test"])
    assert s.pool == sorted(str(d) for d in lc["folds"]["train"])
    assert (len(s.test), len(s.pool), s.folds, s.fold_seed) == (8, 30, 5, 42)
    assert not ({*s.test, *s.pool} & {"2025-09-01", "2025-11-01", "2026-01-01", "2026-03-01", "2026-05-01", "2026-06-01"})
    assert {len(f) for f in iv.day_folds(s.pool, s.folds, s.fold_seed)} == {6}


def test_load_spec_refuses_overlap_and_bad_folds(tmp_path):
    base = {"name": "x", "data": {"schema": "a.b"}, "folds": 2, "fold_seed": 1, "seeds": [1], "params_from": "m@c",
            "results_table": "a.b.c", "test": ["2024-01-01"], "pool": ["2024-02-01", "2024-03-01"]}
    for change in ({"test": ["2024-02-01"]}, {"folds": 5}, {"pool": ["2024-02-01", "2024-02-01"]}):
        p = tmp_path / "s.yml"
        p.write_text(yaml.safe_dump({**base, **change}))
        with pytest.raises(ValueError):
            iv.load_spec(p)


class _Lin:
    def __init__(self, w): self.w = w
    def predict(self, X): return np.asarray(X, dtype=float) @ self.w


def _fit_point(X, y):
    return _Lin(np.linalg.lstsq(np.asarray(X, dtype=float), np.asarray(y, dtype=float), rcond=None)[0])


def _fit_quantile(X, y, alpha):                      # a crude quantile model: the point model shifted by a residual quantile
    m = _fit_point(X, y)
    r = np.asarray(y, dtype=float) - m.predict(X)
    return type("Q", (), {"predict": lambda self, Z: m.predict(Z) + np.quantile(r, alpha)})()


def _data(n_days=12, rows=800, seed=0, shift_last=0.0):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n_days):
        x = rng.uniform(1, 30, rows)
        noise = rng.normal(0, 0.5 + x / 10) + (shift_last if i == n_days - 1 else 0.0)
        out.append(pd.DataFrame({"obs_date": f"2024-{i + 1:02d}-01", "x": x, "y": 2 * x + noise}))
    return pd.concat(out, ignore_index=True)


def _run(df, test):
    days = sorted(df.obs_date.unique())
    pool = [d for d in days if d not in test]
    return run_seed(df, ["x"], "y", pool, test, iv.day_folds(pool, 3, 42), _fit_point, _fit_quantile), pool


def test_run_seed_gives_three_arms_per_test_day_with_near_target_coverage():
    df = _data()
    test = ["2024-11-01", "2024-12-01"]
    rows, _ = _run(df, test)
    assert sorted({(r["day"], r["arm"]) for r in rows}) == sorted((d, a) for d in test for a in "NCQ")
    cov = {a: np.mean([r["coverage"] for r in rows if r["arm"] == a]) for a in "NCQ"}
    assert all(0.74 <= c <= 0.86 for c in cov.values()), cov


def test_each_model_trains_on_exactly_the_days_the_plan_says():
    df = _data()
    test = ["2024-12-01"]
    pool = [d for d in sorted(df.obs_date.unique()) if d not in test]
    folds = iv.day_folds(pool, 3, 42)
    point_days, quant_days = [], []

    def spy_point(X, y):
        point_days.append(set(df.loc[X.index, "obs_date"]))
        return _fit_point(X, y)

    def spy_quant(X, y, alpha):
        quant_days.append(set(df.loc[X.index, "obs_date"]))
        return _fit_quantile(X, y, alpha)
    run_seed(df, ["x"], "y", pool, test, folds, spy_point, spy_quant)
    assert len(point_days) == len(folds) + 1
    for held, seen in zip(folds, point_days):           # cross-fit: all pool days except the held fold
        assert seen == set(pool) - set(held)
    assert point_days[-1] == set(pool)                   # final point model: every pool day, no test day
    assert quant_days == [set(pool), set(pool)]          # both quantile models: every pool day, no test day


def test_a_drifted_test_day_lowers_coverage_and_run_seed_rejects_bad_input():
    df = _data(shift_last=6.0)
    rows, pool = _run(df, ["2024-12-01"])
    assert next(r["coverage"] for r in rows if r["arm"] == "N") < 0.6
    with pytest.raises(ValueError):
        run_seed(df, ["x"], "y", pool, ["2024-12-01"], [pool[:3]], _fit_point, _fit_quantile)   # folds miss days
    with pytest.raises(ValueError):
        run_seed(df, ["x"], "y", pool, [pool[0]], iv.day_folds(pool, 3, 42), _fit_point, _fit_quantile)  # overlap


def test_to_day_results_averages_seeds_and_feeds_judge():
    rows = [{"day": f"d{i}", "arm": a, "n": 100, "coverage": c + s, "width": w}
            for s in (-0.01, 0.01) for i in range(8) for a, c, w in (("N", 0.8, 10.0), ("C", 0.8, 8.0), ("Q", 0.8, 9.9))]
    res = iv.to_day_results(rows)
    assert {a: len(v) for a, v in res.items()} == {"N": 8, "C": 8, "Q": 8}
    assert res["N"][0].coverage == pytest.approx(0.8)
    ship, _ = iv.judge(res)
    assert ship == "C"
