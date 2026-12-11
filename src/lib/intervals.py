"""Prediction ranges for Model 1 (docs/M1_UNCERTAINTY_PLAN.md). Pure Python/NumPy, no Spark.

Three ways to turn a point prediction into [lo, hi]: N (one constant half-width), C (a half-width per
band of predicted minutes), Q (quantile models; fitted elsewhere, judged here). `judge` is the frozen
pass rule from the plan; the verdict comes from code, not from a person reading numbers.
"""
from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

COVERAGE = 0.80                  # nominal coverage (decision, plan §1)
BAND_EDGES = (5.0, 10.0, 20.0)   # predicted minutes: <5, 5-10, 10-20, 20+ (decision, plan §3)
MIN_BAND_ROWS = 200              # a band with fewer out-of-sample errors falls back to the global half-width
POOLED_RANGE = (0.77, 0.83)      # plan §5
PER_DAY_RANGE = (0.70, 0.90)
MIN_DAYS_IN_RANGE = 6            # of 8
MIN_NARROWER = 0.10
MIN_DAYS_NARROWER = 6


def halfwidth(abs_err, q: float = COVERAGE) -> float:
    """Split-conformal half-width: the ceil((n+1)q)-th smallest absolute error (the largest if that is > n)."""
    e = np.sort(np.asarray(abs_err, dtype=float))
    if e.size == 0:
        raise ValueError("no errors to calibrate on")
    k = min(math.ceil((e.size + 1) * q), e.size)
    return float(e[k - 1])


def band_index(pred, edges=BAND_EDGES) -> np.ndarray:
    """0 for pred < edges[0], 1 for edges[0] <= pred < edges[1], and so on."""
    return np.searchsorted(np.asarray(edges, dtype=float), np.asarray(pred, dtype=float), side="right")


def band_halfwidths(pred, abs_err, edges=BAND_EDGES, q: float = COVERAGE, min_rows: int = MIN_BAND_ROWS) -> list[float]:
    """One half-width per band; a band with fewer than `min_rows` errors uses the global half-width."""
    pred, abs_err = np.asarray(pred, dtype=float), np.asarray(abs_err, dtype=float)
    if pred.shape != abs_err.shape:
        raise ValueError("pred and abs_err must have the same shape")
    glob, idx = halfwidth(abs_err, q), band_index(pred, edges)
    return [halfwidth(abs_err[idx == b], q) if (idx == b).sum() >= min_rows else glob for b in range(len(edges) + 1)]


def make_range(pred, half, edges=BAND_EDGES) -> tuple[np.ndarray, np.ndarray]:
    """[lo, hi] from a constant half-width (float) or one per band (list). lo is clipped at 0: time cannot be negative."""
    pred = np.asarray(pred, dtype=float)
    h = np.full(pred.shape, float(half)) if np.isscalar(half) else np.asarray(half, dtype=float)[band_index(pred, edges)]
    return np.maximum(pred - h, 0.0), pred + h


def coverage(y, lo, hi) -> float:
    y, lo, hi = (np.asarray(a, dtype=float) for a in (y, lo, hi))
    return float(((y >= lo) & (y <= hi)).mean())


def mean_width(lo, hi) -> float:
    return float((np.asarray(hi, dtype=float) - np.asarray(lo, dtype=float)).mean())


def day_folds(days: list[str], k: int = 5, seed: int = 42) -> list[list[str]]:
    """k folds of day names: shuffle inside each year (seeded), then deal round-robin so sizes differ by at most 1."""
    rng, by_year = random.Random(seed), defaultdict(list)
    for d in sorted(days):
        by_year[d[:4]].append(d)
    order: list[str] = []
    for y in sorted(by_year):
        ds = by_year[y][:]
        rng.shuffle(ds)
        order += ds
    return [sorted(order[i::k]) for i in range(k)]


@dataclass(frozen=True)
class DayResult:
    day: str
    n: int
    coverage: float
    width: float


def _pooled(rs: list[DayResult], attr: str) -> float:
    return sum(getattr(r, attr) * r.n for r in rs) / sum(r.n for r in rs)


def calibrated(rs: list[DayResult]) -> bool:
    in_days = sum(PER_DAY_RANGE[0] <= r.coverage <= PER_DAY_RANGE[1] for r in rs)
    return POOLED_RANGE[0] <= _pooled(rs, "coverage") <= POOLED_RANGE[1] and in_days >= MIN_DAYS_IN_RANGE


def beats_n(rs: list[DayResult], n_rs: list[DayResult]) -> bool:
    nar = {r.day: r.width for r in n_rs}
    return sum(r.width <= (1 - MIN_NARROWER) * nar[r.day] for r in rs) >= MIN_DAYS_NARROWER


def judge(results: dict[str, list[DayResult]]) -> tuple[str, str]:
    """(shipped arm, one-line text). `results` maps 'N', 'C', 'Q' to their per-day results, same days in each."""
    days = {a: sorted(r.day for r in rs) for a, rs in results.items()}
    if len({tuple(d) for d in days.values()}) != 1:
        raise ValueError("every arm must have the same days")
    cal = {a: calibrated(rs) for a, rs in results.items()}
    win = {a: cal[a] and beats_n(results[a], results["N"]) for a in ("C", "Q")}
    pooled = {a: _pooled(rs, "coverage") for a, rs in results.items()}
    width = {a: _pooled(rs, "width") for a, rs in results.items()}
    cand = [a for a in ("C", "Q") if win[a]]
    ship = min(cand, key=lambda a: width[a]) if cand else "N"
    text = " | ".join(f"{a}: cov {pooled[a]:.3f} width {width[a]:.2f} {'calibrated' if cal[a] else 'NOT calibrated'}"
                      + (" beats N" if win.get(a) else "") for a in sorted(results))
    note = "" if cal["N"] else " | N itself is not calibrated: the error drifts between periods"
    return ship, f"ship {ship} | {text}{note}"


# ---- the spec file (experiments/m1_intervals.yml) ----------------------------------------------------

@dataclass(frozen=True)
class IntervalSpec:
    name: str
    schema: str
    test: list[str]
    pool: list[str]
    folds: int
    fold_seed: int
    seeds: list[int]
    params_from: str
    results_table: str
    spec_hash: str


def load_spec(path) -> IntervalSpec:
    import hashlib
    from pathlib import Path

    import yaml
    path = Path(path)
    raw = yaml.safe_load(path.read_text())
    test, pool = sorted(str(d) for d in raw["test"]), sorted(str(d) for d in raw["pool"])
    if set(test) & set(pool):
        raise ValueError(f"days in both test and pool: {sorted(set(test) & set(pool))}")
    if len(set(test)) != len(test) or len(set(pool)) != len(pool):
        raise ValueError("a day is listed twice")
    k = int(raw["folds"])
    if not 2 <= k <= len(pool):
        raise ValueError("folds must be between 2 and the number of pool days")
    return IntervalSpec(name=raw["name"], schema=raw["data"]["schema"], test=test, pool=pool, folds=k,
                        fold_seed=int(raw["fold_seed"]), seeds=[int(s) for s in raw["seeds"]],
                        params_from=raw["params_from"], results_table=raw["results_table"],
                        spec_hash=hashlib.sha256(path.read_bytes()).hexdigest()[:16])


def to_day_results(rows: list[dict]) -> dict[str, list[DayResult]]:
    """Rows (day, arm, n, coverage, width) from several seeds -> per arm, one DayResult per day (mean over seeds)."""
    acc: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        acc[(r["arm"], r["day"])].append(r)
    out: dict[str, list[DayResult]] = defaultdict(list)
    for (arm, day), rs in sorted(acc.items()):
        out[arm].append(DayResult(day, int(rs[0]["n"]), float(np.mean([r["coverage"] for r in rs])),
                                  float(np.mean([r["width"] for r in rs]))))
    return dict(out)
