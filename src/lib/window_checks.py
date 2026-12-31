"""Data checks for a collection window (docs/COLLECTION_WINDOW_PLAN.md section 7). Pure: the notebook reads the data and prints what these say."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

MIN_COMPLETENESS = 0.90       # at least this share of the expected polls must have landed
MAX_ERROR_SHARE = 0.05        # and at most this share of poll attempts may have failed


def expected_polls(poll_seconds: float, interval_seconds: float) -> int:
    """How many polls a burst of `poll_seconds` makes at one poll per `interval_seconds` (the first poll is at second 0): see src/poller.py."""
    if interval_seconds <= 0:
        raise ValueError(f"the poll interval must be positive, got {interval_seconds}")
    return int(math.floor(poll_seconds / interval_seconds)) + 1


def poll_health(*, written: int, errors: int, expected: int) -> dict:
    if written <= 0:
        return {"verdict": "nothing collected", "completeness": 0.0, "error_share": None}
    completeness = written / expected
    error_share = errors / (written + errors)
    if error_share > MAX_ERROR_SHARE:
        verdict = "many errors"
    elif completeness < MIN_COMPLETENESS:
        verdict = "incomplete"
    else:
        verdict = "ok"
    return {"verdict": verdict, "completeness": completeness, "error_share": error_share}


def cadence_report(snaps: pd.DataFrame) -> dict:
    """Gaps between consecutive reports of the same aircraft (seconds), and how many timestamps carry a sub-second part (the smoothing and
    as-of code truncate to whole seconds on purpose; this says how much that matters)."""
    if snaps.empty:
        return {"n_gaps": 0, "median_gap_s": None, "p90_gap_s": None, "share_gt_60s": None, "share_gt_300s": None, "subsecond_share": None}
    d = snaps.sort_values(["icao", "snapshot_ts"])
    gap = d.groupby("icao")["snapshot_ts"].diff().dt.total_seconds().dropna().to_numpy()
    sub = ((d["snapshot_ts"].dt.microsecond != 0)).mean()
    if len(gap) == 0:
        return {"n_gaps": 0, "median_gap_s": None, "p90_gap_s": None, "share_gt_60s": None, "share_gt_300s": None, "subsecond_share": float(sub)}
    return {"n_gaps": int(len(gap)), "median_gap_s": float(np.median(gap)), "p90_gap_s": float(np.percentile(gap, 90)),
            "share_gt_60s": float((gap > 60.5).mean()), "share_gt_300s": float((gap > 300).mean()), "subsecond_share": float(sub)}
