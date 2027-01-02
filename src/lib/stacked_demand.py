"""Building blocks of a stacked Model 2 v2: the weekday/slot climatology plus the live Model 1 feed (docs/STACKED_MODEL2_PLAN.md). Pure: no Spark, no I/O.

Everything that could leak the test day into a training day's features takes an explicit set of days to use or exclude, so the nested leave-one-day-out
validation can be exact (tests/test_stacked_demand.py pins it). The models use parameters fixed in advance; nothing here tunes on a result.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pandas as pd

H = 4                       # forecast bins (one hour)
WIDTH = 15                  # minutes per bin
Z90 = 1.2815515655446004    # the spread the served climatology uses: mean + Z90 * sqrt(max(mean, 1))
DIST_EDGES = (25.0, 60.0)           # nm: d0 <= 25 < d1 <= 60 < d2
ALT_EDGES = (3000.0, 6000.0, 12000.0)   # ft: a0 <= 3000 < a1 <= 6000 < a2 <= 12000 < a3 (closed on the right)
CELLS = [f"d{i}a{j}" for i in range(3) for j in range(4)]
FEATURES = (["clim", "feed_raw", "feed_alt", "feed_prob"] + [f"{k}_{i}" for k in ("raw", "alt", "prob") for i in range(H)]
            + ["n_inbound", "b", "hour_sin", "hour_cos"])
LGB_PARAMS = {"objective": "poisson", "n_estimators": 200, "learning_rate": 0.05, "num_leaves": 8, "min_child_samples": 50, "random_state": 1,
              "verbose": -1, "n_jobs": 1}
RIDGE_ALPHA = 1.0


def bin_counts(offsets_min, weights=None, n_bins: int = H, width: int = WIDTH) -> np.ndarray:
    """Predicted landings per bin: offsets (minutes from the issue time) in [width*b, width*(b+1)); offsets outside 0 to n_bins*width are ignored."""
    off = np.asarray(offsets_min, dtype=float)
    w = np.ones(off.shape) if weights is None else np.asarray(weights, dtype=float)
    if w.shape != off.shape:
        raise ValueError("weights must have one value per offset")
    out = np.zeros(n_bins)
    for b in range(n_bins):
        out[b] = w[(off >= width * b) & (off < width * (b + 1))].sum()
    return out


def cell_of(dist_nm: float, alt_ft: float) -> str:
    d = int(np.searchsorted(DIST_EDGES, dist_nm, side="left"))
    a = int(np.searchsorted(ALT_EDGES, alt_ft, side="left"))
    return f"d{d}a{a}"


def cell_counts(offsets_min, dist_nm, alt_ft, n_bins: int = H, width: int = WIDTH) -> np.ndarray:
    """(n_bins, 12) predicted landings per bin and landing-chance cell: times a vector of cell rates it gives the weighted bin counts."""
    off = np.asarray(offsets_min, dtype=float)
    idx = np.array([CELLS.index(cell_of(d, a)) for d, a in zip(dist_nm, alt_ft)], dtype=int)
    out = np.zeros((n_bins, len(CELLS)))
    for b in range(n_bins):
        sel = (off >= width * b) & (off < width * (b + 1))
        for c in idx[sel]:
            out[b, c] += 1
    return out


def land_rates(per_day: dict, exclude=()) -> dict:
    """Landing rate per cell from `per_day` = {day: {cell: (landed, n)}}, leaving out the days in `exclude`. A cell with no rows in the kept days gets the
    overall rate of the kept days. Nothing left to estimate from is an error."""
    kept = [d for d in per_day if d not in set(exclude)]
    tot = {c: [0, 0] for c in CELLS}
    for d in kept:
        for c, (landed, n) in per_day[d].items():
            tot[c][0] += landed
            tot[c][1] += n
    all_n = sum(v[1] for v in tot.values())
    if all_n == 0:
        raise ValueError("no rows left to estimate landing rates from")
    overall = sum(v[0] for v in tot.values()) / all_n
    return {c: (tot[c][0] / tot[c][1] if tot[c][1] else overall) for c in CELLS}


def profile(frames: dict, use) -> dict:
    """The served climatology: mean arrivals per (weekday, slot) and per ('*', slot) over the days in `use`; a bin with no touchdown row is NaN in the frame
    and skipped (not zero), exactly as `demand_lib.to_day_frames` and `forecast_demand.py` build it. frames = {date: (dow, array of 96 with NaN)}."""
    acc: dict = {}
    for d in use:
        dow, arr = frames[d]
        for s in range(96):
            if not np.isnan(arr[s]):
                acc.setdefault((int(dow), s), []).append(float(arr[s]))
                acc.setdefault(("*", s), []).append(float(arr[s]))
    return {k: float(np.mean(v)) for k, v in acc.items()}


def clim_bins(prof: dict, dow: int, slot: int, n_bins: int = H) -> list[float]:
    """Climatology for the bins slot .. slot+n_bins-1 of one day: (weekday, slot), else the all-weekday mean, else 0. No wrap past midnight."""
    out = []
    for i in range(n_bins):
        s = slot + i
        out.append(0.0 if s >= 96 else float(prof.get((int(dow), s), prof.get(("*", s), 0.0))))
    return out


def feature_row(slot: int, b: int, clim, counts: dict, n_inbound: int) -> dict:
    """One row of features for an issue time (its slot) and a horizon bin b. `counts` = {'raw'|'alt'|'prob': 4 predicted-landing counts}."""
    hour = slot * WIDTH / 60.0
    row = {"clim": float(clim[b]), "feed_raw": float(counts["raw"][b]), "feed_alt": float(counts["alt"][b]), "feed_prob": float(counts["prob"][b])}
    for k in ("raw", "alt", "prob"):
        for i in range(H):
            row[f"{k}_{i}"] = float(counts[k][i])
    row.update({"n_inbound": float(n_inbound), "b": int(b), "hour_sin": math.sin(hour / 24 * 2 * math.pi), "hour_cos": math.cos(hour / 24 * 2 * math.pi)})
    return {c: row[c] for c in FEATURES}


def _check(X: pd.DataFrame) -> pd.DataFrame:
    if list(X.columns) != FEATURES:
        raise ValueError(f"features must be exactly {FEATURES}")
    return X


class RidgeStack:
    """S1: one ridge regression per horizon bin on [clim, feed_raw, feed_alt, feed_prob]; predictions are clipped at 0."""
    cols = ["clim", "feed_raw", "feed_alt", "feed_prob"]

    def fit(self, X: pd.DataFrame, y):
        from sklearn.linear_model import Ridge
        X, y = _check(X), np.asarray(y, dtype=float)
        self.models = {}
        for b in range(H):
            sel = (X["b"] == b).to_numpy()
            self.models[b] = Ridge(alpha=RIDGE_ALPHA).fit(X.loc[sel, self.cols], y[sel])
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        X = _check(X)
        out = np.zeros(len(X))
        for b, m in self.models.items():
            sel = (X["b"] == b).to_numpy()
            if sel.any():
                out[sel] = m.predict(X.loc[sel, self.cols])
        return np.clip(out, 0.0, None)


class LgbStack:
    """S2 (the primary): one LightGBM model with a Poisson objective on all features; parameters fixed in advance (`LGB_PARAMS`)."""

    def fit(self, X: pd.DataFrame, y):
        import lightgbm as lgb
        X = _check(X)
        self.model = lgb.LGBMRegressor(**LGB_PARAMS).fit(X, np.asarray(y, dtype=float))
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return np.clip(self.model.predict(_check(X)), 0.0, None)


def q90(mean: float) -> float:
    return float(mean + Z90 * math.sqrt(max(mean, 1.0)))


def to_run(T: dt.datetime, means) -> dict:
    """A forecast run in the shape `lib.warning_rule.evaluate` takes."""
    return {"scored_at": T, "bins": [{"bin_start": T + dt.timedelta(minutes=WIDTH * i), "mean": float(m), "q90": q90(float(m))} for i, m in enumerate(means)]}
