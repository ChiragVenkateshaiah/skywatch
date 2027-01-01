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


def seen_split(first_ingest_by_day: dict, model_created) -> tuple[list, list]:
    """(seen, unseen) days. A day is seen if it entered the pipeline strictly before the model was created.
    Equal to the creation time counts as unseen-unknown, so it is treated as seen (the safe side)."""
    seen = sorted(d for d, t in first_ingest_by_day.items() if t <= model_created)
    unseen = sorted(d for d, t in first_ingest_by_day.items() if t > model_created)
    return seen, unseen


def split_unseen(unseen_days_sorted, n_check: int = 3) -> tuple[list, list]:
    """Decision D5, option A: the newest `n_check` unseen days check the range, the older ones calibrate it.
    The two lists never share a day; the check is then a real test of the width on the newest era."""
    days = sorted(unseen_days_sorted)
    if n_check < 1 or len(days) <= n_check:
        raise ValueError(f"need more than {n_check} unseen days to split, have {len(days)}")
    return days[:-n_check], days[-n_check:]


def calibrate(pdf, feats, target, model, calib_days, check_days, *, day_col="obs_date", q: float = 0.80) -> dict:
    """Half-width from the model's own absolute errors on `calib_days`, then coverage on each of `check_days`.
    `model` only needs .predict(X). The two day lists must not share a day."""
    from lib import intervals as iv   # local: keeps this module importable without numpy-heavy work at import

    if set(calib_days) & set(check_days):
        raise ValueError("a day is in both the calibration and the check set")
    for d in [*calib_days, *check_days]:
        if not (pdf[day_col] == d).any():
            raise ValueError(f"no rows for day {d}")
    cal = pdf[pdf[day_col].isin(calib_days)]
    err = np.abs(np.asarray(model.predict(cal[feats]), dtype=float) - cal[target].to_numpy(dtype=float))
    half = iv.halfwidth(err, q)
    check, n_all, n_in = [], 0, 0
    for d in check_days:
        x = pdf[pdf[day_col] == d]
        p = np.asarray(model.predict(x[feats]), dtype=float)
        y = x[target].to_numpy(dtype=float)
        lo, hi = iv.make_range(p, half)
        inside = int(((y >= lo) & (y <= hi)).sum())
        n_all, n_in = n_all + len(x), n_in + inside
        check.append({"day": d, "n": int(len(x)), "covered": inside, "coverage": inside / len(x)})
    return {"halfwidth_min": half, "n_errors": int(err.size), "calib_mae": float(err.mean()),
            "check": check, "check_covered": n_in, "check_n": n_all,
            "check_coverage": n_in / n_all if n_all else None}


def covered_sql(error_col: str = "error_min", half_col: str = "halfwidth_min") -> str:
    """The SQL for `predictions_scored.covered`. Same rule as `covered_flags`: |error| <= the width that was
    shown; no width shown (NULL, or NaN, which Spark would call larger than every error) gives NULL,
    never true and never false."""
    return f"CASE WHEN {half_col} IS NULL OR isnan({half_col}) THEN NULL ELSE abs({error_col}) <= {half_col} END"


def coverage_health_rows(per_day: dict, now, *, floor_pct: int = COVERAGE_FLOOR_PCT,
                         min_rows: int = MIN_COVERAGE_ROWS, check: str = "coverage") -> list[dict]:
    """`model_health` rows for the range check (plan §3.5). `per_day` maps day -> (n_covered, n) over scored rows
    that were shown with a range. One overall row decides the alert; one row per day makes a bad day visible.
    A day alone is never `significant` (a short day would false-alarm): a low day reads `moderate`, a day with
    fewer than `min_rows` rows reads `insufficient_data`. Too few rows overall is `insufficient_data`, never "none".
    `value` is NaN, not None, when there is no reading (a pandas column of only None breaks Spark inference)."""
    def row(metric, c, n, severity, value, detail):
        return {"checked_at": now, "check_type": check, "metric_name": metric,
                "value": float("nan") if value is None else float(value), "severity": severity, "detail": detail}

    tot_c = sum(c for c, _ in per_day.values())
    tot_n = sum(n for _, n in per_day.values())
    o = coverage_row(tot_c, tot_n, floor_pct, min_rows)
    rows = [row("coverage", tot_c, tot_n, o["severity"], o["value"], o["detail"])]
    for day in sorted(per_day):
        c, n = per_day[day]
        d = coverage_row(c, n, floor_pct, min_rows)
        sev = {"significant": "moderate"}.get(d["severity"], d["severity"])
        rows.append(row(f"coverage_{day}", c, n, sev, d["value"], d["detail"]))
    return rows


def replay_per_day(pdf, feats, target, model, half: float, check_days, *, day_col="obs_date") -> dict:
    """Replay check (decision D3b): for each day the model never saw, how many true times fall inside the range the
    stored width gives (same rule and same clip at 0 as `calibrate` and the live `covered` flag).
    Returns {day: (n_covered, n)}, the input of `coverage_health_rows`. A day with no rows is an error, not a zero."""
    if half is None:
        raise ValueError("no stored half-width for this model version; run calibrate_interval first")
    out = {}
    for d in check_days:
        x = pdf[pdf[day_col] == d]
        if not len(x):
            raise ValueError(f"no rows for day {d}")
        p = np.asarray(model.predict(x[feats]), dtype=float)
        y = x[target].to_numpy(dtype=float)
        lo, hi = make_range(p, half)
        out[str(d)] = (int(((y >= lo) & (y <= hi)).sum()), int(len(x)))
    return out


# ---- cross-fitted width for a retrained model (docs/RANGE_WIDTH_PLAN.md sections 3 and 8) ---------------------

CROSSFIT_FOLDS = 5           # frozen by the user, 2026-12-30
CROSSFIT_FOLD_SEED = 42      # frozen: the same fold layout as the M1 uncertainty work
CROSSFIT_TARGET = 0.80       # frozen: target coverage of the width
CROSSFIT_SOURCE = "crossfit_calibration"


class DayQualityError(ValueError):
    """gold_day_quality is missing, empty, stale, or does not allow the check day: stop, never guess."""


def accept_width(n_covered: int, n: int, floor_pct: int = COVERAGE_FLOOR_PCT) -> bool:
    """The frozen acceptance rule: the final model's coverage on the check day is at least `floor_pct` %.
    Integer comparison (like usable_day): 69.9 % is never rounded up to a pass. No check rows is an error."""
    if n <= 0:
        raise ValueError("no check rows: nothing to accept on")
    if n_covered < 0 or n_covered > n:
        raise ValueError(f"n_covered {n_covered} is outside 0..{n}")
    return n_covered * 100 >= n * floor_pct


def check_day_quality(quality, counted_days: dict, frame_day_counts: dict, test_day: str) -> list[str]:
    """Usable days from `gold_day_quality`, or DayQualityError.

    `quality` has columns day, training_rows and usable (or status == 'USABLE'). `counted_days` maps day -> training rows from a FRESH
    recount with the table's own cut (`dq.day_counts_sql(schema, 20)`: only days with at least 20 touchdowns). `frame_day_counts`
    maps day -> rows of the training frame just built, which ALSO holds month-end spill-over days (a few rows, fewer than 20 touchdowns): those
    are in no usable pool and no error set, they only train, so they are tolerated. Measured 2026-12-30: 91 frame days, 44 table days.
    Stale = the table and the fresh recount disagree on which days exist or on a day's rows. The frame must match the recount on every counted day."""
    if quality is None or len(quality) == 0:
        raise DayQualityError("gold_day_quality is empty")
    usable_col = quality["usable"].astype(bool) if "usable" in quality else quality["status"].eq("USABLE")
    by_day = {str(d): (int(n), bool(u)) for d, n, u in zip(quality["day"], quality["training_rows"], usable_col)}
    counted = {str(d): int(n) for d, n in counted_days.items()}
    missing, extra = sorted(set(counted) - set(by_day)), sorted(set(by_day) - set(counted))
    moved = sorted(d for d in set(counted) & set(by_day) if by_day[d][0] != counted[d])
    if missing or extra or moved:
        parts = [f"{what}: {days[:5]}" for what, days in (("counted but not in the table", missing),
                                                           ("in the table but no longer counted", extra),
                                                           ("row counts changed", moved)) if days]
        raise DayQualityError(f"gold_day_quality is stale ({'; '.join(parts)}); rebuild it before calibrating")
    off = sorted(d for d, n in counted.items() if int(frame_day_counts.get(d, 0)) != n)
    if off:
        raise DayQualityError(f"the training frame and a fresh count disagree on {len(off)} days, first: {off[:5]}; "
                              "the frame must be built with the same filters as the table")
    if test_day not in by_day or not by_day[test_day][1]:
        raise DayQualityError(f"the test day {test_day} is not a usable day in gold_day_quality")
    return sorted(d for d, (_, u) in by_day.items() if u)


def _coverage_item(n_covered: int, n: int) -> dict:
    return {"n": int(n), "covered": int(n_covered), "coverage": n_covered / n}


def crossfit_width(df, feats, target, fit_fn, final_model, usable_days, test_day, *, day_col="obs_date",
                   k: int = CROSSFIT_FOLDS, seed: int = CROSSFIT_FOLD_SEED, q: float = CROSSFIT_TARGET) -> dict:
    """A half-width from pooled out-of-fold absolute errors, checked on the final model and a day in no fold.

    `fit_fn(train_df)` returns a model with .predict(X) (injected: no Spark, no MLflow here). The pool is the
    usable days except `test_day`, split into `k` year-stratified day folds (`lib.intervals.day_folds`). Each fold's
    model trains on ALL other rows except the test day (thin days included, like the registered model) and
    predicts only its held-out days; those absolute errors give the width. The check is `final_model` on `test_day`."""
    from lib import intervals as iv

    if test_day not in set(df[day_col]):
        raise ValueError(f"no rows for the test day {test_day}")
    pool = sorted(set(usable_days) - {test_day})
    have = set(df[day_col])
    missing = [d for d in pool if d not in have]
    if missing:
        raise ValueError(f"no rows for usable days: {missing[:5]}")
    if not 2 <= k <= len(pool):
        raise ValueError(f"folds must be between 2 and the {len(pool)} usable days, got {k}")
    folds = iv.day_folds(pool, k, seed)
    not_test = df[df[day_col] != test_day]
    errs, preds, per_day = [], [], {}
    for held in folds:
        is_held = not_test[day_col].isin(held)
        train, hold = not_test[~is_held], not_test[is_held]
        if len(train) == 0 or len(hold) == 0:
            raise ValueError("a fold has no training rows or no held-out rows")
        if test_day in set(train[day_col]) or set(held) & set(train[day_col]):
            raise ValueError("fold leak: the test day or a held-out day is in the training set")
        model = fit_fn(train)
        p_hold = np.asarray(model.predict(hold[feats]), dtype=float)
        e = np.abs(p_hold - hold[target].to_numpy(dtype=float))
        errs.append(e)
        preds.append(p_hold)
        for d in held:
            per_day[d] = e[(hold[day_col] == d).to_numpy()]
    all_err = np.concatenate(errs)
    all_pred = np.concatenate(preds)
    half = iv.halfwidth(all_err, q)
    days = [{"day": d, **_coverage_item(int((per_day[d] <= half).sum()), len(per_day[d]))} for d in sorted(per_day)]
    by_year: dict[str, list[int]] = {}
    for r in days:
        c, n = by_year.setdefault(r["day"][:4], [0, 0])
        by_year[r["day"][:4]] = [c + r["covered"], n + r["n"]]
    t = df[df[day_col] == test_day]
    p = np.asarray(final_model.predict(t[feats]), dtype=float)
    lo, hi = iv.make_range(p, half)
    y = t[target].to_numpy(dtype=float)
    n_in = int(((y >= lo) & (y <= hi)).sum())
    return {"halfwidth_min": half, "n_errors": int(all_err.size), "oof_mae": float(all_err.mean()),
            "oof_pred": all_pred.tolist(), "oof_abs_err": all_err.tolist(),   # aligned out-of-fold values as lists (a result compares equal), for lib.range_bands
            "per_day": days, "by_year": {y_: _coverage_item(*v) for y_, v in sorted(by_year.items())},
            "check": {"day": test_day, **_coverage_item(n_in, len(t))},
            "check_covered": n_in, "check_n": int(len(t)), "check_coverage": n_in / len(t),
            "folds": folds, "thin_days_in_training": sorted(have - set(pool) - {test_day})}
