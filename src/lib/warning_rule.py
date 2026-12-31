"""The M3 warning rule: "the forecast says an overload is coming" (docs/M3_WARNING_PLAN.md). Pure Python, no Spark.

Written before any alert is turned on. The ML models predict; this only compares the Model 2 demand forecast with a
capacity the user gives (AAR per hour / 4 per 15-minute bin). SkyWatch has no gate or crew data, so nothing here
says how many people are needed. Three layers, each tested alone:

  evaluate()      one forecast run -> a state (warn / watch / ok / stale / no_forecast)
  should_notify() state history -> send a message now or not (no spam while a warning stays on)
  judge()/replay() notifications vs what really arrived -> true and false alarms, caught and missed overloads
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

BIN_MIN = 15
HORIZON_BINS = 4        # look at the first hour of the forecast (decision D2)
MIN_BINS = 2            # warn only when at least 2 of those 4 bins are over capacity (decision D2)
MAX_AGE_MIN = 30        # a forecast older than this is "stale": it never says ok and never warns (decision D2)
COOLDOWN_MIN = 30       # while a warning stays on, remind at most this often (decision D2)

WARN, WATCH, OK, STALE, NO_FORECAST = "warn", "watch", "ok", "stale", "no_forecast"


def capacity_per_bin(aar_per_hour: float) -> float:
    if not aar_per_hour > 0:
        raise ValueError(f"AAR must be a positive number, got {aar_per_hour}")
    return aar_per_hour / (60 / BIN_MIN)


def evaluate(run: dict | None, now: dt.datetime, aar_per_hour: float, *, horizon_bins: int = HORIZON_BINS,
             min_bins: int = MIN_BINS, max_age_min: float = MAX_AGE_MIN) -> dict:
    """One forecast run -> a state.

    `run` = {"scored_at": datetime, "bins": [{"bin_start": datetime, "mean": x, "q90": y}, ...]} in horizon order.
    warn  : at least `min_bins` of the first `horizon_bins` bins have mean > capacity (strictly greater).
    watch : some bin has mean > capacity or q90 > capacity, but fewer than `min_bins` are over. Never notifies.
    ok    : no bin in the window has even q90 above capacity.
    stale : the run is older than `max_age_min`: we do not know, so we do not say ok. no_forecast: no run or no bins.
    """
    cap = capacity_per_bin(aar_per_hour)
    if not run or not run.get("bins"):
        return {"state": NO_FORECAST, "capacity_per_bin": cap, "reason": "no forecast run"}
    age = (now - run["scored_at"]).total_seconds() / 60
    if age < 0:
        raise ValueError("forecast scored in the future of `now`")
    window = run["bins"][:horizon_bins]
    over = [b for b in window if b["mean"] > cap]
    risk = [b for b in window if b["mean"] <= cap < b["q90"]]
    out = {"capacity_per_bin": cap, "age_min": age, "n_over": len(over), "n_at_risk": len(risk),
           "first_over_bin": over[0]["bin_start"] if over else None,
           "peak_mean": max(b["mean"] for b in window), "window_bins": [b["bin_start"] for b in window]}
    if age > max_age_min:
        return {**out, "state": STALE, "reason": f"forecast is {age:.0f} min old (limit {max_age_min:.0f})"}
    if len(over) >= min_bins:
        state = WARN
    elif over or risk:
        state = WATCH
    else:
        state = OK
    return {**out, "state": state, "reason": f"{len(over)} of {len(window)} bins over {cap:g}, {len(risk)} at risk"}


def should_notify(prev_state: str | None, state: str, minutes_since_last_notify: float | None,
                  cooldown_min: float = COOLDOWN_MIN) -> bool:
    """Send when a warning starts, and remind once per `cooldown_min` while it stays on. Nothing else sends.
    `minutes_since_last_notify` is None when nothing was sent yet."""
    if state != WARN:
        return False
    if prev_state != WARN:
        return True
    return minutes_since_last_notify is None or minutes_since_last_notify >= cooldown_min


@dataclass(frozen=True)
class Notification:
    at: dt.datetime
    window_bins: tuple          # bin_start of each bin in the window the warning looked at
    first_over_bin: dt.datetime


def _ratio(n: int, d: int):
    return None if d == 0 else n / d


def judge(notes: list[Notification], actual_by_bin: dict, aar_per_hour: float, days: float | None = None) -> dict:
    """Notifications against what really arrived.

    A notification is TRUE when at least one bin in its window really had more arrivals than capacity and starts
    after the notification (a warning that arrives after the overload began does not count), FALSE when every
    bin in its window has a count and none was over, UNJUDGED when a bin it needed has no count.
    An overload bin (actual > capacity) is CAUGHT when some notification before it has that bin in its window.
    """
    cap = capacity_per_bin(aar_per_hour)
    overloads = sorted(b for b, n in actual_by_bin.items() if n > cap)
    true = false = unjudged = 0
    for n in notes:
        later = [b for b in n.window_bins if b > n.at]
        if any(actual_by_bin.get(b, 0) > cap for b in later):
            true += 1
        elif all(b in actual_by_bin for b in later):
            false += 1
        else:
            unjudged += 1
    caught = sum(1 for o in overloads if any(n.at < o and o in n.window_bins for n in notes))
    return {"n_notifications": len(notes), "true": true, "false": false, "unjudged": unjudged,
            "n_overloads": len(overloads), "caught": caught, "missed": len(overloads) - caught,
            "precision": _ratio(true, true + false), "recall": _ratio(caught, len(overloads)),
            "false_per_day": None if not days else false / days, "capacity_per_bin": cap}


def replay(runs: list[dict], actual_by_bin: dict, aar_per_hour: float, *, days: float | None = None,
           horizon_bins: int = HORIZON_BINS, min_bins: int = MIN_BINS, max_age_min: float = MAX_AGE_MIN,
           cooldown_min: float = COOLDOWN_MIN) -> dict:
    """Run the whole rule over recorded forecast runs, evaluating each at its own scoring time, then judge it.
    Returns {"notifications": [...], "states": [(scored_at, state), ...], "judged": judge(...)}."""
    prev = None
    last_sent = None
    notes, states = [], []
    for run in sorted(runs, key=lambda r: r["scored_at"]):
        now = run["scored_at"]
        ev = evaluate(run, now, aar_per_hour, horizon_bins=horizon_bins, min_bins=min_bins, max_age_min=max_age_min)
        since = None if last_sent is None else (now - last_sent).total_seconds() / 60
        if should_notify(prev, ev["state"], since, cooldown_min):
            notes.append(Notification(now, tuple(ev["window_bins"]), ev["first_over_bin"]))
            last_sent = now
        states.append((now, ev["state"]))
        prev = ev["state"]
    return {"notifications": notes, "states": states, "judged": judge(notes, actual_by_bin, aar_per_hour, days)}
