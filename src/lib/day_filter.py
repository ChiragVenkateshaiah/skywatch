"""Thin-day filter for training (docs/THIN_DAY_EXCLUSION_PLAN.md). Option A: join to `gold_day_quality.usable` through this helper.

Opt-in: `day_filter` is `all` (default: nothing is checked, nothing is filtered, behaviour is today's) or `usable`. With `usable` the helper REFUSES
to train, with a named error that says why, when the day-quality table is missing or stale, its thresholds differ from `lib/dq.py`, no day is usable,
or the held-out day is not usable. It never silently falls back to all days. A refusal is an exception: the job fails visibly, so downstream tasks
(the promotion gate) do not run on a model that was not trained.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd

from lib import dq

MODES = ("all", "usable")
TABLE = "gold_day_quality"


class DayFilterError(RuntimeError):
    """Base class: every refusal is one of the subclasses below and carries a reason."""


class MissingTableError(DayFilterError):
    pass


class StaleTableError(DayFilterError):
    pass


class ThresholdMismatchError(DayFilterError):
    pass


class NoUsableDaysError(DayFilterError):
    pass


class HeldOutDayNotUsableError(DayFilterError):
    pass


def parse_mode(value) -> str:
    mode = (value or "").strip().lower() if isinstance(value, str) else ""
    if mode not in MODES:
        raise ValueError(f"day_filter must be one of {MODES}, got {value!r}")
    return mode


def usable_days(quality: pd.DataFrame) -> list[str]:
    """Days whose `usable` flag is exactly True, sorted. An unknown (null) flag is never treated as usable."""
    flag = quality["usable"].map(lambda v: v is True or (isinstance(v, bool) and v) or (hasattr(v, "item") and v.item() is True))
    return sorted(str(d) for d in quality.loc[flag, "day"])


def _day(d) -> str:
    return d.isoformat() if isinstance(d, (dt.date, dt.datetime)) else str(d)


def _show(days, n=5) -> str:
    days = sorted(days)
    return ", ".join(days[:n]) + (f" and {len(days) - n} more" if len(days) > n else "")


def check_day_quality(quality: pd.DataFrame, fresh_counts: pd.DataFrame, test_date) -> list[str]:
    """Validate the table against a fresh count and the held-out day. Returns the usable days, or raises a named DayFilterError.

    `fresh_counts` = `dq.day_counts_sql` result (columns day, training_rows, touchdowns, confirmed), computed now from the gold tables.
    Stale = the set of days differs (a day missing from the table, or a day the table has that gold no longer has) or any of the three counts differs.
    """
    need = {"day", "training_rows", "touchdowns", "confirmed_touchdowns", "usable", "min_training_rows", "min_confirmed_share"}
    if not need <= set(quality.columns):
        raise StaleTableError(f"{TABLE} is not the expected table: missing columns {sorted(need - set(quality.columns))}")
    for col, want in (("min_training_rows", dq.MIN_TRAINING_ROWS), ("min_confirmed_share", dq.MIN_CONFIRMED_SHARE)):
        bad = sorted({v for v in quality[col].dropna().tolist() if v != want})
        if bad:
            raise ThresholdMismatchError(f"{TABLE} was built with {col} {bad}, lib/dq.py now uses {want}: rebuild the table")
    have = {str(r.day): (int(r.training_rows), int(r.touchdowns), int(r.confirmed_touchdowns)) for r in quality.itertuples()}
    gold = {str(r.day): (int(r.training_rows), int(r.touchdowns), int(r.confirmed)) for r in fresh_counts.itertuples()}
    missing, extra = sorted(set(gold) - set(have)), sorted(set(have) - set(gold))
    changed = sorted(d for d in set(gold) & set(have) if gold[d] != have[d])
    if missing or extra or changed:
        parts = []
        if missing:
            parts.append(f"days in gold but not in the table: {_show(missing)}")
        if extra:
            parts.append(f"days in the table but not in gold: {_show(extra)}")
        if changed:
            parts.append(f"counts changed for: {_show(changed)}")
        raise StaleTableError(f"{TABLE} is stale ({'; '.join(parts)}): rebuild it before training with day_filter=usable")
    days = usable_days(quality)
    if not days:
        raise NoUsableDaysError(f"no usable day in {TABLE}; nothing to train on")
    held = _day(test_date)
    if held not in days:
        where = "is not usable (thin)" if held in have else "is not in the table"
        raise HeldOutDayNotUsableError(f"the held-out test day {held} {where}; pick a usable test day or train with day_filter=all")
    return days


def load_usable_days(spark, schema: str, test_date, min_touchdowns: int = 20) -> list[str]:
    """Read `<schema>.gold_day_quality`, recount from the gold tables (one query) and return the usable days, or raise."""
    full = f"{schema}.{TABLE}"
    if not spark.catalog.tableExists(full):
        raise MissingTableError(f"{full} does not exist: create it (job skywatch_gold_day_quality, or the gold build in full mode) before using day_filter=usable")
    quality = spark.table(full).toPandas()
    fresh = spark.sql(dq.day_counts_sql(schema, min_touchdowns)).toPandas()
    return check_day_quality(quality, fresh, test_date)


def filter_to_days(sdf, days, ts_col: str = "snapshot_ts"):
    """Keep exactly the rows whose calendar day (the table's own definition: date_format(ts, 'yyyy-MM-dd')) is in `days`."""
    from pyspark.sql import functions as F
    return sdf.where(F.date_format(F.col(ts_col), "yyyy-MM-dd").isin(list(days)))


def apply_day_filter(spark, sdf, mode, schema: str, test_date, min_touchdowns: int = 20):
    """`all`: returns (sdf, None) without touching spark or any table. `usable`: returns (filtered sdf, the usable days) or raises."""
    if parse_mode(mode) == "all":
        return sdf, None
    days = load_usable_days(spark, schema, test_date, min_touchdowns)
    return filter_to_days(sdf, days), days
