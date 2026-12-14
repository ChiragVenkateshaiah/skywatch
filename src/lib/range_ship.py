"""Pure helpers to ship the Model 1 prediction range (docs/M1_RANGE_SHIP_PLAN.md). No Spark, no I/O.

The notebooks call these; the tests pin them. A range never uses a width it was not given:
no width for the model version means no range, not a made-up one.
"""
from __future__ import annotations

import math

import numpy as np

from lib.intervals import make_range

COVERAGE_FLOOR_PCT = 70      # alert floor (decision D4): coverage below 70 % is a problem
MIN_COVERAGE_ROWS = 200      # fewer scored rows than this: say "insufficient_data" (decision D4)


def pick_halfwidth(rows: list[dict], model_version: int) -> float | None:
    """The half-width stored for exactly this model version, or None. Never a neighbour version's width."""
    found = [r for r in rows if int(r["model_version"]) == int(model_version)]
    if not found:
        return None
    if len(found) > 1:
        raise ValueError(f"{len(found)} half-widths for model version {model_version}; keep one")
    h = float(found[0]["halfwidth_min"])
    if not math.isfinite(h) or h <= 0:
        raise ValueError(f"half-width for version {model_version} must be a positive number, got {h}")
    return h


def range_for(pred, half: float | None):
    """(lo, hi, half) arrays for a constant half-width. No width: (None, None, None). lo is clipped at 0."""
    if half is None:
        return None, None, None
    pred = np.asarray(pred, dtype=float)
    lo, hi = make_range(pred, half)
    return lo, hi, np.full(pred.shape, float(half))


def covered_flags(error_min, half) -> np.ndarray:
    """True where the actual time is inside the range that was shown: |error| <= the half-width of that row.
    A NaN half-width (a row shown without a range) is never counted as covered."""
    e = np.abs(np.asarray(error_min, dtype=float))
    h = np.asarray(half, dtype=float)
    return e <= h


def coverage_row(n_covered: int, n: int, floor_pct: int = COVERAGE_FLOOR_PCT,
                 min_rows: int = MIN_COVERAGE_ROWS) -> dict:
    """One monitor row for the live or replay coverage check.
    Integer comparison (like usable_day): 69.9 % can never round up to a pass at a 70 % floor."""
    if n_covered < 0 or n_covered > n:
        raise ValueError(f"n_covered {n_covered} is outside 0..{n}")
    if n < min_rows:
        return {"severity": "insufficient_data", "value": None,
                "detail": f"{n} scored rows, need >= {min_rows}"}
    value = n_covered / n
    low = n_covered * 100 < n * floor_pct
    return {"severity": "significant" if low else "none", "value": value,
            "detail": f"coverage {100 * value:.1f} % on {n} rows (floor {floor_pct} %)"}


def unseen_days(candidate_days, train_days) -> list:
    """Days the model did not train on, in order. Calibrating on a day the model saw would make the
    errors too small and the range too narrow, so the caller must stop on an overlap (see check_unseen)."""
    seen = set(train_days)
    return [d for d in candidate_days if d not in seen]


def check_unseen(candidate_days, train_days) -> list:
    """The candidate days, or ValueError naming the days the model saw."""
    overlap = sorted(set(candidate_days) & set(train_days))
    if overlap:
        raise ValueError(f"the model trained on {len(overlap)} of these days: {[str(d) for d in overlap]}")
    return list(candidate_days)
