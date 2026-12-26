"""Pure rules for src/monitor.py (docs/M3_WARNINGS_PLAN.md). No Spark, no I/O.

Every check returns a row with the same keys. A check that cannot judge returns
severity `insufficient_data`, never nothing: a silent job and a healthy job must look different.
Only severity `significant` is meant to alert. `info` rows are for reading, never for alerting.
"""
from __future__ import annotations

import datetime as dt
import math

from lib import range_ship
from lib.drift import psi_severity

MIN_DAY_ROWS = 20          # a per-day coverage value on fewer rows is not shown as a value
MIN_PRIOR_DAYS = 3         # volume check needs this many prior days with data
LOW_VOLUME_SHARE = 0.2     # today's count below 20 % of the expected count so far is low


def _row(checked_at, check_type, metric, value, severity, detail) -> dict:
    return {"checked_at": checked_at, "check_type": check_type, "metric_name": metric,
            "value": value, "severity": severity, "detail": detail}


def skip_row(checked_at, check_type: str, metric: str, detail: str) -> dict:
    return _row(checked_at, check_type, metric, None, "insufficient_data", detail)


def _isnum(x) -> bool:
    return x is not None and isinstance(x, (int, float)) and math.isfinite(x)


# ---- B1: coverage ----
def coverage_rows(checked_at, per_day, floor_pct: int = range_ship.COVERAGE_FLOOR_PCT,
                  min_rows: int = range_ship.MIN_COVERAGE_ROWS) -> list[dict]:
    """First row: the window total (`coverage_live`), the only one that can be `significant`.
    Then one `coverage_day:<day>` row per day (`info`, or `insufficient_data` on few rows).
    `per_day` is a list of (day, n_covered, n) for rows of the champion with a range shown."""
    per_day = sorted(per_day, key=lambda t: str(t[0]))
    n_cov = sum(int(c) for _, c, _ in per_day)
    n = sum(int(m) for _, _, m in per_day)
    r = range_ship.coverage_row(n_cov, n, floor_pct, min_rows)
    out = [_row(checked_at, "coverage", "coverage_live", r["value"], r["severity"], r["detail"])]
    for day, c, m in per_day:
        c, m = int(c), int(m)
        if m < MIN_DAY_ROWS:
            out.append(_row(checked_at, "coverage", f"coverage_day:{day}", None, "insufficient_data",
                            f"{m} scored rows, need >= {MIN_DAY_ROWS}"))
        else:
            out.append(_row(checked_at, "coverage", f"coverage_day:{day}", c / m, "info",
                            f"coverage {100 * c / m:.1f} % on {m} rows (one day; does not alert)"))
    return out


def replay_coverage_row(checked_at, check_coverage, version, floor_pct: int = range_ship.COVERAGE_FLOOR_PCT) -> dict:
    """The replay check (decision D3): the coverage stored by calibrate_interval on days the model
    had not seen. It is a stored value, not a new scoring; the detail says so.
    Compared as an integer per mille so 0.699 never rounds up to a pass at a 70 % floor."""
    if not _isnum(check_coverage):
        return skip_row(checked_at, "coverage", "coverage_replay", f"no stored check coverage for v{version}")
    low = round(float(check_coverage) * 10000) < floor_pct * 100
    return _row(checked_at, "coverage", "coverage_replay", float(check_coverage),
                "significant" if low else "none",
                f"v{version} stored check coverage {100 * check_coverage:.1f} % on days it had not seen "
                f"(stored by calibration, not re-scored; floor {floor_pct} %)")


# ---- B3: fixes ----
def day_fraction(now: dt.datetime) -> float:
    """Part of the UTC day that has passed (0.0 at 00:00, 0.25 at 06:00)."""
    now = now.astimezone(dt.timezone.utc)
    return (now.hour * 3600 + now.minute * 60 + now.second) / 86400


def volume_row(checked_at, today_n, median_n, n_prior_days: int, day_fraction: float) -> dict:
    """Today's report count against the part of the 7-day median that should exist by now.
    Old rule compared a half-finished day with a whole day, so the 00:00 run always said 'low'."""
    metric = "reports_today"
    expected = (median_n or 0) * day_fraction
    if n_prior_days < MIN_PRIOR_DAYS:
        return skip_row(checked_at, "volume", metric, f"only {n_prior_days} prior days with data")
    if not _isnum(median_n) or median_n <= 0 or expected <= 0:
        return skip_row(checked_at, "volume", metric,
                        f"no expected count yet (median {median_n}, {100 * day_fraction:.0f} % of the day)")
    low = today_n * 100 < expected * (LOW_VOLUME_SHARE * 100)
    return _row(checked_at, "volume", metric, float(today_n), "significant" if low else "none",
                f"{today_n} reports today vs {expected:.0f} expected by now "
                f"(7-day median {median_n:.0f}, {100 * day_fraction:.0f} % of the day)")


def performance_row(checked_at, rolling_mae, registered_mae, n, min_n, regression_pct, window_days) -> dict:
    metric = "rolling_mae_min"
    if not _isnum(registered_mae) or registered_mae <= 0:
        return skip_row(checked_at, "performance", metric, f"no usable registered test MAE ({registered_mae})")
    if (n or 0) < min_n or not _isnum(rolling_mae):
        return skip_row(checked_at, "performance", metric,
                        f"{n or 0} matched predictions in the last {window_days}d (need >= {min_n})")
    pct = 100 * (rolling_mae - registered_mae) / registered_mae
    return _row(checked_at, "performance", metric, float(rolling_mae),
                "significant" if pct > regression_pct else "none",
                f"rolling MAE {rolling_mae:.3f} vs registered {registered_mae:.3f} "
                f"({pct:+.1f}%, n={n}, last {window_days}d)")


def drift_row(checked_at, feature: str, value: float, n_ref: int, n_live: int) -> dict:
    sev = psi_severity(value)
    if sev == "unknown":
        return skip_row(checked_at, "feature_drift", feature, f"PSI is NaN ({n_ref} ref rows, {n_live} live rows)")
    return _row(checked_at, "feature_drift", feature, float(value), sev,
                f"PSI {value:.3f} ({n_ref} ref rows, {n_live} live rows)")
