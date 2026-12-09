"""Weather features for Model 1 (docs/WEATHER_PLAN.md §4): an as-of join of METAR onto position
reports, in pandas, so the same code runs in training, scoring and unit tests.

Leakage rule: a position report only ever sees a METAR issued **at or before** its timestamp,
and not older than `max_age_min` (older counts as missing = NaN; LightGBM handles NaN).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

WX_FEATURES = [
    "wx_wind_kt", "wx_gust_kt", "wx_headwind_kt", "wx_crosswind_kt",
    "wx_vis_sm", "wx_ceiling_ft", "wx_ifr", "wx_age_min",
]
# KATL's parallel runways are 08/26 (about 090/270 degrees); an arrival uses whichever end faces
# the wind, so the headwind is the favourable (absolute) component along that axis.
RUNWAY_AXIS_DEG = 270.0
MAX_AGE_MIN = 90.0


def runway_components(wind_dir_deg: float, wind_kt: float) -> tuple[float, float]:
    """(headwind, crosswind) in kt along the 08/26 axis. Calm gives (0, 0); a missing direction with
    wind (variable) gives NaN."""
    if wind_kt is None or math.isnan(wind_kt):
        return math.nan, math.nan
    if wind_kt == 0:
        return 0.0, 0.0
    if wind_dir_deg is None or math.isnan(wind_dir_deg):
        return math.nan, math.nan
    a = math.radians(wind_dir_deg - RUNWAY_AXIS_DEG)
    return abs(wind_kt * math.cos(a)), abs(wind_kt * math.sin(a))


def signed_headwind(wind_dir_deg: float, wind_kt: float) -> float:
    """Wind component along the 08/26 axis, west (a 270-degree wind) positive: it tells west flow
    from east flow, which the absolute headwind of `runway_components` does not."""
    if wind_kt is None or math.isnan(wind_kt):
        return math.nan
    if wind_kt == 0:
        return 0.0
    if wind_dir_deg is None or math.isnan(wind_dir_deg):
        return math.nan
    return wind_kt * math.cos(math.radians(wind_dir_deg - RUNWAY_AXIS_DEG))


def add_weather_features(pdf: pd.DataFrame, metar: pd.DataFrame, max_age_min: float = MAX_AGE_MIN) -> pd.DataFrame:
    """Return `pdf` plus the WX_FEATURES columns. `pdf` needs a UTC `snapshot_ts`; `metar` is the
    `silver_metar` table (obs_ts, wind_dir_deg, wind_kt, gust_kt, vis_sm, ceiling_ft, flight_category)."""
    out = pdf.copy()
    m = metar.copy()
    m["obs_ts"] = pd.to_datetime(m["obs_ts"], utc=True)
    m = m.sort_values("obs_ts").reset_index(drop=True)
    comp = [runway_components(d, w) for d, w in zip(m["wind_dir_deg"].astype(float), m["wind_kt"].astype(float))]
    m["wx_headwind_kt"] = [c[0] for c in comp]
    m["wx_crosswind_kt"] = [c[1] for c in comp]
    m["wx_flow_kt"] = [signed_headwind(d, k) for d, k in zip(m["wind_dir_deg"].astype(float), m["wind_kt"].astype(float))]
    m["wx_wind_kt"] = m["wind_kt"].astype(float)
    m["wx_gust_kt"] = m["gust_kt"].astype(float).fillna(m["wx_wind_kt"])    # no gust reported = steady wind
    m["wx_vis_sm"] = m["vis_sm"].astype(float)
    m["wx_ceiling_ft"] = m["ceiling_ft"].astype(float)
    m["wx_ifr"] = m["flight_category"].isin(["IFR", "LIFR"]).astype(float)
    m["_obs_ts"] = m["obs_ts"]
    cols = ["obs_ts", "_obs_ts", "wx_flow_kt", *[c for c in WX_FEATURES if c != "wx_age_min"]]

    left = out[["snapshot_ts"]].copy()
    left["snapshot_ts"] = pd.to_datetime(left["snapshot_ts"], utc=True)
    left["_row"] = np.arange(len(left))
    left = left.sort_values("snapshot_ts")
    joined = pd.merge_asof(left, m[cols], left_on="snapshot_ts", right_on="obs_ts", direction="backward")
    age = (joined["snapshot_ts"] - joined["_obs_ts"]).dt.total_seconds() / 60.0
    stale = age.isna() | (age > max_age_min)
    joined["wx_age_min"] = age.where(~stale)
    for c in [*WX_FEATURES, "wx_flow_kt"]:
        if c != "wx_age_min":
            joined[c] = joined[c].where(~stale)
    joined = joined.sort_values("_row")
    for c in [*WX_FEATURES, "wx_flow_kt"]:
        out[c] = joined[c].to_numpy(dtype="float64")
    return out


PHYSICAL_FEATURES = ["wx_headwind_kt", "wx_crosswind_kt", "wx_vis_sm", "wx_ceiling_ft"]
WIND_FEATURES = ["wx_headwind_kt", "wx_crosswind_kt"]
SKY_FEATURES = ["wx_vis_sm", "wx_ceiling_ft"]


def make_folds(fog: list[str], clear_for_fog: dict[str, str], k: int = 5) -> list[list[str]]:
    """k lists of held-out days: each fog day goes to exactly one fold, with its matched clear day."""
    return [[d for f in sorted(fog)[i::k] for d in (f, clear_for_fog[f])] for i in range(k)]


def fog_verdict(fog_gains: list[float], clear_gains: list[float]) -> tuple[bool, str]:
    """The pass rule of experiment 2 (docs/WEATHER_PLAN.md). Gains are fractions, (B - C) / B."""
    wins = sum(g > 0 for g in fog_gains)
    mean_fog = sum(fog_gains) / len(fog_gains)
    mean_clear = sum(clear_gains) / len(clear_gains)
    passed = wins >= 15 and mean_fog >= 0.02 and mean_clear >= -0.01
    text = (f"fog days won {wins}/{len(fog_gains)} (need 15) | mean fog gain {mean_fog:+.1%} (need +2.0%) | "
            f"mean clear-day change {mean_clear:+.1%} (floor -1.0%)")
    return passed, text


def make_day_folds(days: list[str], k: int = 5) -> list[list[str]]:
    """k lists of held-out days: the sorted days dealt out in turn, each day in exactly one fold."""
    return [sorted(days)[i::k] for i in range(k)]


def prod_verdict(gains: list[float]) -> tuple[bool, str]:
    """The pass rule of experiment 4 (docs/WEATHER_PLAN.md). Gains are fractions, (B - S) / B per day."""
    wins = sum(g > 0 for g in gains)
    mean, worst = sum(gains) / len(gains), min(gains)
    passed = wins >= 19 and mean >= 0.02 and worst >= -0.10
    text = (f"S won {wins}/{len(gains)} days (need 19) | mean gain {mean:+.1%} (need +2.0%) | "
            f"worst day {worst:+.1%} (floor -10%)")
    return passed, text
