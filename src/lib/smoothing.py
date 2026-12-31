"""Causal trailing-window smoothing of the motion features (docs/SMOOTHING_PLAN.md, step 2).

Frozen definition: for each report, the plain MEAN of the same segment's non-null values of a feature over the reports
with `snapshot_ts` in (t - W, t], this report included. No report after t ever enters. Null if the window has no value.
W is in SECONDS (180 or 300), never a report count: history is 60 s apart, live scoring 15 s apart.
Timestamps are taken in whole seconds (like Spark's `unix_timestamp`); the lower edge is OPEN (a report exactly W seconds
earlier is out). Two reports in the same second are both in each other's window.

`smooth_reference` is the slow, obvious pandas version the tests use; `add_smoothed_features` is the Spark version the
experiment runner and, later, scoring use. They must agree (tests/test_smoothing.py).
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

WINDOWS = (180, 300)
RAW = {"gs": "gs_kt", "vrate": "vrate_fpm", "closure": "closure_kt", "turn_rate": "turn_rate_dps"}
UNIT = {"gs": "kt", "vrate": "fpm", "closure": "kt", "turn_rate": "dps"}
_NAME = re.compile(r"^(gs|vrate|closure|turn_rate)_sm(\d+)_(kt|fpm|dps)$")


def _check_window(window_s: int) -> int:
    if window_s not in WINDOWS:
        raise ValueError(f"window must be one of {WINDOWS} seconds (the plan's frozen values), got {window_s}")
    return int(window_s)


def column(key: str, window_s: int) -> str:
    return f"{key}_sm{_check_window(window_s)}_{UNIT[key]}"


def smoothed_columns(window_s: int) -> list[str]:
    return [column(k, window_s) for k in RAW]


SMOOTH_COLUMNS = {c for w in WINDOWS for c in smoothed_columns(w)}


def window_of(col: str) -> int:
    m = _NAME.match(col)
    if not m:
        raise ValueError(f"{col!r} is not a smoothed column name")
    return int(m.group(2))


def windows_needed(columns) -> set[int]:
    return {window_of(c) for c in columns if c in SMOOTH_COLUMNS}


def _whole_seconds(ts: pd.Series) -> np.ndarray:
    ts = pd.to_datetime(ts)
    if ts.dt.tz is not None:
        raise ValueError("snapshot_ts must be naive (no time zone), as in the gold tables")
    return ((ts - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1)).to_numpy(dtype="int64")


def smooth_reference(df: pd.DataFrame, window_s: int, *, seg_col: str = "seg_id", ts_col: str = "snapshot_ts") -> pd.DataFrame:
    """The four smoothed columns for every row of `df` (same index), per the frozen definition. O(n^2) per segment: tests only."""
    w = _check_window(window_s)
    t_all = _whole_seconds(df[ts_col])
    out = pd.DataFrame(np.nan, index=df.index, columns=smoothed_columns(w), dtype="float64")
    for _, pos in df.reset_index(drop=True).groupby(seg_col, sort=False).indices.items():
        t = t_all[pos]
        inside = (t[None, :] > t[:, None] - w) & (t[None, :] <= t[:, None])        # inside[i, j]: report j is in i's window
        for key, raw in RAW.items():
            v = df[raw].to_numpy(dtype="float64")[pos]
            ok = inside & ~np.isnan(v)[None, :]
            n = ok.sum(axis=1)
            tot = (ok * np.nan_to_num(v)[None, :]).sum(axis=1)
            out.iloc[pos, out.columns.get_loc(column(key, w))] = np.where(n > 0, tot / np.maximum(n, 1), np.nan)
    return out


def add_smoothed_features(sdf, window_s: int, *, seg_col: str = "seg_id", ts_col: str = "snapshot_ts"):
    """Spark: add the four smoothed columns. Run it on the WHOLE segment, before any row filter (target range, speed, nulls):
    a filter applied first would cut the history a later row sees, and live scoring has no such cut.
    Assumes whole-second timestamps (the pollers write 15 s or 60 s cadence); sub-second parts are truncated."""
    from pyspark.sql import Window
    from pyspark.sql import functions as F

    w = _check_window(window_s)
    win = Window.partitionBy(seg_col).orderBy(F.unix_timestamp(F.col(ts_col))).rangeBetween(-(w - 1), 0)   # [t-(W-1), t] = (t-W, t]
    for key, raw in RAW.items():
        sdf = sdf.withColumn(column(key, w), F.avg(F.col(raw).cast("double")).over(win))
    return sdf
