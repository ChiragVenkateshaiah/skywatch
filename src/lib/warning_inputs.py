"""Inputs for the M3 replay (docs/M3_WARNING_PLAN.md step 3). Pure Python, no Spark.

Turns table rows into what `lib.warning_rule.replay` expects:
  build_runs()           forecast rows (scored_at, bin_start_ts, horizon_step, predicted_mean, predicted_q90) -> `runs`
  build_actual_by_bin()  confirmed touchdown timestamps -> {bin_start: arrivals}, 15-minute bins

A bin with no data is ABSENT from `actual_by_bin`, never 0: the judge reads "absent" as "unknown" (unjudged), and
"0" as "nothing landed". Zero is only filled in for days the caller declares fully covered.
All timestamps are naive (the tables hold them without a zone); a zone-aware value is refused, not guessed.
"""
from __future__ import annotations

import datetime as dt

from lib.warning_rule import BIN_MIN


def _naive(ts, what: str) -> dt.datetime:
    if isinstance(ts, dt.datetime) and ts.tzinfo is not None:
        raise ValueError(f"{what} must be a naive datetime, got a zone-aware one: {ts!r}")
    return ts


def build_runs(rows) -> list[dict]:
    """One run per `scored_at`, bins in horizon order: {"scored_at", "bins": [{"bin_start", "mean", "q90"}]}.

    A run is cut at the first missing `horizon_step` (steps must be 0, 1, 2, ...) or null `predicted_mean`, so a
    data gap can never slide a later bin into the rule's first-hour window. A null `predicted_q90` falls back to the
    mean. Two rows for the same run and step raise ValueError."""
    grouped: dict = {}
    for r in rows:
        scored = _naive(r["scored_at"], "scored_at")
        _naive(r["bin_start_ts"], "bin_start_ts")
        step = int(r["horizon_step"])
        steps = grouped.setdefault(scored, {})
        if step in steps:
            raise ValueError(f"duplicate horizon_step {step} in the run scored at {scored}")
        steps[step] = r
    runs = []
    for scored in sorted(grouped):
        bins = []
        for step in range(len(grouped[scored])):
            r = grouped[scored].get(step)
            if r is None or r["predicted_mean"] is None:
                break
            mean = float(r["predicted_mean"])
            q90 = mean if r["predicted_q90"] is None else float(r["predicted_q90"])
            bins.append({"bin_start": r["bin_start_ts"], "mean": mean, "q90": q90})
        runs.append({"scored_at": scored, "bins": bins})
    return runs


def _bin_of(ts: dt.datetime) -> dt.datetime:
    return ts.replace(minute=ts.minute - ts.minute % BIN_MIN, second=0, microsecond=0)


def _as_date(d) -> dt.date:
    if isinstance(d, dt.datetime):
        return d.date()
    if isinstance(d, dt.date):
        return d
    return dt.date.fromisoformat(str(d))


def build_actual_by_bin(touchdown_ts, covered_days=()) -> dict:
    """Confirmed touchdown timestamps -> {bin_start: count} in 15-minute bins.

    Only bins that got a touchdown appear. For each day in `covered_days` (the caller declares the day fully
    observed) every one of its 96 bins is present, with 0 where nothing landed."""
    out: dict = {}
    for ts in touchdown_ts:
        if ts is None:
            continue
        b = _bin_of(_naive(ts, "touchdown_ts"))
        out[b] = out.get(b, 0) + 1
    for d in covered_days:
        start = dt.datetime.combine(_as_date(d), dt.time())
        for i in range(24 * 60 // BIN_MIN):
            out.setdefault(start + dt.timedelta(minutes=BIN_MIN * i), 0)
    return out
