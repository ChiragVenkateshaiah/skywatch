"""As-of scoring of a collection window (docs/COLLECTION_WINDOW_PLAN.md). Pure helpers and SQL builders: no I/O of their own.

After a window, reconstruct what Model 1 and Model 2 would have said at each moment T using only rows at or before T, so the predictions have real
outcomes from the same window. It is a *replay on live data*, never live scoring: rows carry RUN_KIND, and they go to their own tables, not to the
tables the App reads. Valid only while nothing at T depends on later rows (pinned by tests/test_window_asof.py).
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from lib import range_ship as rs

RUN_KIND = "window_replay_live_asof"
PREDICTIONS_TABLE = "window_predictions"
FORECAST_TABLE = "window_demand_forecast"
SCORED_TABLE = "window_predictions_scored"
TARGET_PCT = 80                 # the range's design target (docs/M1_RANGE_SHIP_PLAN.md)
LANDING_LEAD_MIN = 20.0         # one prediction per landing: the one made closest to this many minutes before touchdown


def _utc(ts: dt.datetime, name: str) -> dt.datetime:
    if ts.tzinfo is None or ts.utcoffset() is None:
        raise ValueError(f"{name} needs a timezone (use UTC), got a naive datetime: {ts!r}")
    return ts.astimezone(dt.timezone.utc)


def asof_times(start: dt.datetime, end: dt.datetime, *, step_min: int = 10, first_after_min: int = 30, lead_out_min: int = 60) -> list[dt.datetime]:
    """The moments to reconstruct: from `first_after_min` after the window start, every `step_min`, up to `lead_out_min` before the end (so every
    prediction has that long for its aircraft to land while collection was still running). Refuses a window with no such time."""
    start, end = _utc(start, "window start"), _utc(end, "window end")
    if step_min <= 0:
        raise ValueError(f"step_min must be positive, got {step_min}")
    if first_after_min < 0 or lead_out_min < 0:
        raise ValueError("first_after_min and lead_out_min cannot be negative")
    if end <= start:
        raise ValueError(f"window end {end} is not after its start {start}")
    first, last = start + dt.timedelta(minutes=first_after_min), end - dt.timedelta(minutes=lead_out_min)
    if first > last:
        raise ValueError(f"no as-of time fits: first {first:%H:%M} is after the last allowed {last:%H:%M}")
    out, cur = [], first
    while cur <= last:
        out.append(cur)
        cur += dt.timedelta(minutes=step_min)
    return out


def inbound_sql(read_stream: str, freshness_min: int, max_dist_nm: float, asof_ts: dt.datetime | None = None) -> str:
    """The Model 1 scoring query. With `asof_ts` None it is `score_eta.py`'s query (a test keeps them identical); with a time, the only change is
    the window filter: rows at or before `asof_ts` and within `freshness_min` of it, instead of "of the newest snapshot in the table"."""
    if asof_ts is None:
        window = (f"WHERE snapshot_ts >= (SELECT max(snapshot_ts) FROM {read_stream}.gold_tracks)\n"
                  f"                         - INTERVAL {freshness_min} MINUTES")
    else:
        lit = f"TIMESTAMP '{_utc(asof_ts, 'as-of time'):%Y-%m-%dT%H:%M:%S}+00:00'"
        window = f"WHERE snapshot_ts <= {lit}\n    AND snapshot_ts >= {lit} - INTERVAL {freshness_min} MINUTES"
    return f"""
  WITH latest AS (
    SELECT *, row_number() OVER (PARTITION BY icao ORDER BY snapshot_ts DESC) AS rn
    FROM {read_stream}.gold_tracks
    {window}
  ),
  inbound_ct AS (
    -- keep identical to gold_arrival_tracks in build_gold.py: only the rings the backfill
    -- (100 nm) and the live poller (250 nm) both cover
    SELECT minute_ts, apt_icao, sum(n_inbound) AS n_inbound_common_rings
    FROM {read_stream}.gold_congestion
    WHERE ring IN ('00-40', '40-100')
    GROUP BY 1, 2
  )
  SELECT /*+ BROADCAST(c) */ l.*, coalesce(c.n_inbound_common_rings, 0) AS airport_inbound_count
  FROM latest l
  LEFT JOIN inbound_ct c
    ON c.minute_ts = date_trunc('MINUTE', l.snapshot_ts) AND c.apt_icao = l.apt_icao
  WHERE l.rn = 1 AND l.inbound_flag AND NOT l.is_grounded
    AND l.dist_to_apt_nm IS NOT NULL AND l.dist_to_apt_nm <= {max_dist_nm}
    AND l.gs_kt IS NOT NULL AND l.gs_kt > 40
"""


def demand_asof(asof_ts: dt.datetime) -> tuple[dt.date, int, int]:
    """(scoring day, the 15-minute bin in progress, Spark day-of-week) for Model 2 as of `asof_ts`: the same rules as score_demand.py."""
    ts = _utc(asof_ts, "as-of time")
    slot = (ts.hour * 60 + ts.minute) // 15
    dow = (ts.date().isoweekday() % 7) + 1          # Spark dayofweek(): 1 = Sunday .. 7 = Saturday
    return ts.date(), slot, dow


def demand_context(counts_by_slot: dict, slot: int) -> list[float]:
    """Arrivals per completed bin before the bin in progress, zeros for bins with no touchdown (as score_demand.py)."""
    return [float(counts_by_slot.get(s, 0)) for s in range(slot)]


def pick_one_per_landing(scored: pd.DataFrame, lead_min: float = LANDING_LEAD_MIN) -> pd.DataFrame:
    """One prediction per landing (aircraft + actual touchdown time): the one made closest to `lead_min` minutes before touchdown, the earlier
    snapshot on a tie. The same aircraft appears in many as-of runs, so counting rows would overstate n; this counts distinct landings."""
    if scored.empty:
        return scored.copy()
    d = scored.assign(_gap=(scored["actual_eta_min"] - lead_min).abs())
    d = d.sort_values(["icao", "actual_touchdown_ts", "_gap", "snapshot_ts"], kind="stable")
    return d.drop_duplicates(["icao", "actual_touchdown_ts"], keep="first").drop(columns="_gap").reset_index(drop=True)


_DIST_CUTS = (("<= 25 nm", None, 25.0), ("25-60 nm", 25.0, 60.0), ("> 60 nm", 60.0, None))


def coverage_summary(one_per_landing: pd.DataFrame, *, floor_pct: int = rs.COVERAGE_FLOOR_PCT, min_n: int = rs.MIN_COVERAGE_ROWS) -> dict:
    """Coverage of the shown range on distinct landings, with n next to every rate. Fewer than `min_n` landings is 'insufficient data', not a verdict."""
    n = len(one_per_landing)
    if n == 0:
        return {"n": 0, "covered": 0, "coverage": None, "enough": False, "floor_pct": floor_pct, "target_pct": TARGET_PCT, "below_floor": False,
                "verdict": "insufficient data", "by_distance": [{"cut": c, "n": 0, "coverage": None} for c, _, _ in _DIST_CUTS]}
    flags = rs.covered_flags(one_per_landing["error_min"], one_per_landing["halfwidth_min"])
    covered = int(flags.sum())
    row = rs.coverage_row(covered, n, floor_pct, min_n)
    dist = one_per_landing["dist_to_apt_nm"].to_numpy(dtype=float)
    cuts = []
    for label, lo, hi in _DIST_CUTS:
        m = np.ones(n, dtype=bool)
        if lo is not None:
            m &= dist > lo
        if hi is not None:
            m &= dist <= hi
        cuts.append({"cut": label, "n": int(m.sum()), "coverage": float(flags[m].mean()) if m.any() else None})
    enough = row["severity"] != "insufficient_data"
    below = row["severity"] == "significant"
    return {"n": n, "covered": covered, "coverage": covered / n, "enough": enough, "floor_pct": floor_pct, "target_pct": TARGET_PCT,
            "below_floor": below, "verdict": "insufficient data" if not enough else ("below the floor" if below else "at or above the floor"),
            "by_distance": cuts}


def match_touchdowns(preds: pd.DataFrame, touchdowns: pd.DataFrame, horizon_min: float = 90.0) -> pd.DataFrame:
    """Attach each prediction's outcome: the aircraft's first touchdown at or after the prediction's snapshot and within `horizon_min`
    (the same rule as `predictions_scored` in score_eta.py). Predictions whose aircraft never landed in the horizon are dropped."""
    cols = list(preds.columns) + ["actual_touchdown_ts", "actual_eta_min", "error_min"]
    if preds.empty or touchdowns.empty:
        return pd.DataFrame(columns=cols)
    p = preds.reset_index(drop=True).assign(_i=np.arange(len(preds)))
    m = p.merge(touchdowns[["icao", "touchdown_ts"]], on="icao")
    delta = (m["touchdown_ts"] - m["snapshot_ts"]).dt.total_seconds() / 60.0
    m = m[(delta >= 0) & (delta <= horizon_min)].assign(actual_eta_min=delta[(delta >= 0) & (delta <= horizon_min)])
    m = m.sort_values(["_i", "touchdown_ts"]).drop_duplicates("_i", keep="first")
    out = m.rename(columns={"touchdown_ts": "actual_touchdown_ts"}).assign(error_min=lambda d: d["predicted_eta_min"] - d["actual_eta_min"])
    return out.drop(columns="_i").reset_index(drop=True)[cols]


def forecast_vs_actual(forecast: pd.DataFrame, counts_by_bin: dict, data_end) -> dict:
    """Model 2's as-of forecasts against the real counts, only for bins that ended inside the collected data (`bin_start + 15 min <= data_end`):
    a bin after the data ended has no recorded touchdowns, and counting it as zero would be wrong. A bin with no touchdown inside the data is zero."""
    if forecast.empty:
        return {"n": 0, "n_runs": 0, "mae": None, "bias": None, "coverage_q10_q90": None}
    f = forecast[forecast["bin_start_ts"] + pd.Timedelta(minutes=15) <= pd.Timestamp(data_end)]
    if f.empty:
        return {"n": 0, "n_runs": 0, "mae": None, "bias": None, "coverage_q10_q90": None}
    actual = f["bin_start_ts"].map(lambda b: float(counts_by_bin.get(b, 0)))
    err = f["predicted_mean"] - actual
    inside = (actual >= f["predicted_q10"]) & (actual <= f["predicted_q90"])
    return {"n": int(len(f)), "n_runs": int(f["asof_ts"].nunique()), "mae": float(err.abs().mean()), "bias": float(err.mean()),
            "coverage_q10_q90": float(inside.mean())}


def demand_valid_times(times: list[dt.datetime], window_start: dt.datetime, tail_bins: int = 8) -> list[dt.datetime]:
    """The as-of times at which Model 2's context is real. Model 2 reads the completed bins of the day (the champion blends the last 4 into its first
    two steps, other variants use the last 8), but a window only has data from its own start; before that the day's bins are empty, not zero arrivals.
    So Model 2 is reconstructed only from `tail_bins` bins after the window start. Model 1 needs no such wait (it reads each aircraft's own track)."""
    if tail_bins <= 0:
        raise ValueError(f"tail_bins must be positive, got {tail_bins}")
    first = _utc(window_start, "window start") + dt.timedelta(minutes=15 * tail_bins)
    return [t for t in times if _utc(t, "as-of time") >= first]
