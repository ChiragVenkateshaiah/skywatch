"""Range half-widths per band of predicted minutes to touchdown (docs/RANGE_BANDS_PLAN.md). Pure: no Spark, no I/O.

One constant width covers a prediction 0-5 minutes out far more often than one 20+ minutes out (v9 on replay: 94 % vs 57 %). The earlier experiment
(docs/M1_UNCERTAINTY_PLAN.md, step 3) judged pooled and per-day coverage and width; this module serves a different, separately stated goal:
coverage that holds by predicted time, which is what a user sees next to an aircraft. It reuses the frozen band edges and the split-conformal width
of `lib.intervals`. The acceptance rule here is PROPOSED, not frozen: it needs the user's approval before any run writes a row. A first draft also
demanded at most 90 % per band; a leave-one-day-out test on the v9 replay days showed that a ceiling on ONE check day mostly measures day-to-day
noise (it rejected well-fitted bands on the easy day), so over-coverage is reported, not failed (it is conservative).
"""
from __future__ import annotations

import math

import numpy as np

from lib import intervals as iv

EDGES = iv.BAND_EDGES                        # (5, 10, 20): the bands frozen in M1_UNCERTAINTY_PLAN section 3; never tuned on check days
LABELS = ("< 5 min", "5-10 min", "10-20 min", "20+ min")
N_BANDS = len(EDGES) + 1
MIN_BAND_ROWS = iv.MIN_BAND_ROWS             # a band with fewer rows uses the global width and is judged by no rule
TARGET = iv.COVERAGE                         # 0.80
FLOOR_PCT = 70                               # PROPOSED: every judged band, and the overall coverage, must be at least 70 %
WIDE_PCT = 90                                # reported, not a failure: a band above this covers more than it needs (too wide to be informative)
SOURCE = "crossfit_bands"


def _edges_of(band: int):
    lo = None if band == 0 else EDGES[band - 1]
    hi = None if band == N_BANDS - 1 else EDGES[band]
    return lo, hi


def band_table(pred, abs_err, *, q: float = TARGET, min_rows: int = MIN_BAND_ROWS) -> list[dict]:
    """One row per band: the split-conformal half-width of that band's absolute errors, its row count, and whether it was thin (then the global
    width). Widths are made non-decreasing with the predicted time: a calmer far band never gets a narrower range than a nearer one."""
    pred, abs_err = np.asarray(pred, dtype=float), np.asarray(abs_err, dtype=float)
    if pred.shape != abs_err.shape:
        raise ValueError("pred and abs_err must have the same shape")
    if pred.size == 0:
        raise ValueError("no errors to calibrate on")
    if np.any(abs_err < 0):
        raise ValueError("abs_err cannot be negative")
    idx = iv.band_index(pred, EDGES)
    glob = iv.halfwidth(abs_err, q)
    out, prev = [], 0.0
    for b in range(N_BANDS):
        n = int((idx == b).sum())
        thin = n < min_rows
        w = glob if thin else iv.halfwidth(abs_err[idx == b], q)
        w = max(w, prev)
        prev = w
        lo, hi = _edges_of(b)
        out.append({"band": b, "label": LABELS[b], "lo_edge": lo, "hi_edge": hi, "halfwidth_min": float(w), "n": n, "thin": thin})
    return out


def pick_band_widths(rows: list[dict], version: int) -> list[float] | None:
    """The stored widths of exactly this model version in band order, or None. None unless there is exactly one valid width for each of the four
    bands, and they do not fall as the prediction grows: scoring then uses the constant width (or none), never a half-set of bands."""
    mine = [r for r in rows if int(r["model_version"]) == int(version)]
    if len(mine) != N_BANDS or sorted(int(r["band"]) for r in mine) != list(range(N_BANDS)):
        return None
    by_band = {int(r["band"]): r["halfwidth_min"] for r in mine}
    try:
        w = [float(by_band[b]) for b in range(N_BANDS)]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(x) and x > 0 for x in w):
        return None
    return w if all(a <= b for a, b in zip(w, w[1:])) else None


def range_for_bands(pred, widths):
    """(lo, hi, half) per row from the band widths; lo is clipped at 0. No widths: (None, None, None)."""
    if widths is None:
        return None, None, None
    pred = np.asarray(pred, dtype=float)
    lo, hi = iv.make_range(pred, list(widths), EDGES)
    half = np.asarray(widths, dtype=float)[iv.band_index(pred, EDGES)]
    return lo, hi, half


def band_coverage(pred, y, widths) -> list[dict]:
    """Rows and covered rows per band for the range these widths give."""
    pred, y = np.asarray(pred, dtype=float), np.asarray(y, dtype=float)
    lo, hi, _ = range_for_bands(pred, widths)
    inside = (y >= lo) & (y <= hi)
    idx = iv.band_index(pred, EDGES)
    return [{"band": b, "label": LABELS[b], "n": int((idx == b).sum()), "covered": int(inside[idx == b].sum())} for b in range(N_BANDS)]


def accept_bands(items: list[dict], *, overall_floor: int = FLOOR_PCT, band_floor: int = FLOOR_PCT, band_ceil: int | None = None,
                 wide_pct: int = WIDE_PCT, min_rows: int = MIN_BAND_ROWS) -> dict:
    """PROPOSED rule (needs the user's approval): on the check day(s), overall coverage is at least `overall_floor` % and every band with at least
    `min_rows` rows has coverage of at least `band_floor` %. Integer comparisons (69.9 % never rounds up). Bands above `wide_pct` % are listed in
    `wide` (information). `band_ceil` is an optional strict variant that also fails a band above it. Thin bands are listed, not judged; with no
    judged band there is nothing to accept on."""
    reasons, insufficient, wide = [], [], []
    n_all, c_all = sum(i["n"] for i in items), sum(i["covered"] for i in items)
    judged = 0
    for i in items:
        if i["n"] < min_rows:
            insufficient.append(i["label"])
            continue
        judged += 1
        if i["covered"] * 100 > i["n"] * wide_pct:
            wide.append(i["label"])
        if i["covered"] * 100 < i["n"] * band_floor:
            reasons.append(f"{i['label']}: coverage {100 * i['covered'] / i['n']:.1f} % is below {band_floor} % (n {i['n']})")
        elif band_ceil is not None and i["covered"] * 100 > i["n"] * band_ceil:
            reasons.append(f"{i['label']}: coverage {100 * i['covered'] / i['n']:.1f} % is above {band_ceil} % (n {i['n']})")
    if judged == 0:
        reasons.append("no band has enough rows to judge")
    if n_all and c_all * 100 < n_all * overall_floor:
        reasons.append(f"overall coverage {100 * c_all / n_all:.1f} % is below {overall_floor} %")
    return {"accepted": not reasons, "reasons": reasons, "insufficient": insufficient, "wide": wide, "overall": (c_all / n_all) if n_all else None,
            "per_band": [{**i, "coverage": (i["covered"] / i["n"]) if i["n"] else None} for i in items]}
