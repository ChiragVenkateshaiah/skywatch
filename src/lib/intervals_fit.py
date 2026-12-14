"""Cross-fit and fit the three range methods for one seed (docs/M1_UNCERTAINTY_PLAN.md §2-3).

The models are injected, so this is tested offline with a small NumPy model and run in the notebook with
LightGBM. A model object only needs `.predict(X)`.
"""
from __future__ import annotations

import numpy as np

from lib import intervals as iv


def run_seed(pdf, feats, target, pool, test, folds, fit_point, fit_quantile, day_col="obs_date"):
    """Rows (day, arm, n, coverage, width) for arms N, C, Q on the held-out `test` days.

    fit_point(X, y) -> model;  fit_quantile(X, y, alpha) -> model.
    `folds` is a list of day lists that together cover `pool` exactly once.
    """
    if sorted(d for f in folds for d in f) != sorted(pool):
        raise ValueError("the folds must cover the pool exactly once")
    if set(test) & set(pool):
        raise ValueError("a test day is in the pool")
    in_pool = pdf[day_col].isin(pool)
    oof_pred, oof_err = [], []
    for held in folds:                                   # out-of-sample errors on every pool day
        tr = pdf[in_pool & ~pdf[day_col].isin(held)]
        ho = pdf[pdf[day_col].isin(held)]
        pred = fit_point(tr[feats], tr[target]).predict(ho[feats])
        oof_pred.append(np.asarray(pred, dtype=float))
        oof_err.append(np.abs(np.asarray(pred, dtype=float) - ho[target].to_numpy(dtype=float)))
    oof_pred, oof_err = np.concatenate(oof_pred), np.concatenate(oof_err)
    half_n = iv.halfwidth(oof_err)
    half_c = iv.band_halfwidths(oof_pred, oof_err)
    pool_df = pdf[in_pool]
    point = fit_point(pool_df[feats], pool_df[target])   # the final model trains on every pool day
    q_lo, q_hi = fit_quantile(pool_df[feats], pool_df[target], 0.5 - iv.COVERAGE / 2), \
        fit_quantile(pool_df[feats], pool_df[target], 0.5 + iv.COVERAGE / 2)
    rows = []
    for day in test:
        d = pdf[pdf[day_col] == day]
        if d.empty:
            raise ValueError(f"no rows for test day {day}")
        y, p = d[target].to_numpy(dtype=float), np.asarray(point.predict(d[feats]), dtype=float)
        a, b = np.asarray(q_lo.predict(d[feats]), dtype=float), np.asarray(q_hi.predict(d[feats]), dtype=float)
        ranges = {"N": iv.make_range(p, half_n), "C": iv.make_range(p, half_c),
                  "Q": (np.maximum(np.minimum(a, b), 0.0), np.maximum(a, b))}
        for arm, (lo, hi) in ranges.items():
            rows.append({"day": day, "arm": arm, "n": int(len(d)), "coverage": iv.coverage(y, lo, hi),
                         "width": iv.mean_width(lo, hi)})
    return rows
