"""Columns an arm may add that are not weather: calendar controls (is the gain just the era or the
season?). Weather columns come from `lib.weather.add_weather_features`."""

from __future__ import annotations

import numpy as np
import pandas as pd

CALENDAR_COLUMNS = ("era_day", "doy_sin", "doy_cos")
ERA_START = pd.Timestamp("2024-01-01")


def add_calendar_features(pdf: pd.DataFrame) -> pd.DataFrame:
    """Add era_day (days since 2024-01-01) and doy_sin / doy_cos (day of year) from `obs_date`."""
    out = pdf.copy()
    dates = pd.to_datetime(out["obs_date"])
    doy = dates.dt.dayofyear.to_numpy() / 365.25 * 2 * np.pi
    out["era_day"] = (dates - ERA_START).dt.days.astype("float64")
    out["doy_sin"], out["doy_cos"] = np.sin(doy), np.cos(doy)
    return out
