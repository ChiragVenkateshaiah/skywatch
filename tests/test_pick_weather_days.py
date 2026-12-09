"""scripts/pick_weather_days.py: the days are chosen by rule."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import pick_weather_days as p  # noqa: E402


def _day(d, vis="10.00", wind="5.00", fog_hours=0):
    return [{"valid": f"{d} {h:02d}:52", "vsby": "1.00" if i < fog_hours else vis, "sknt": wind, "gust": "M",
             "skyc1": "CLR", "skyl1": "M"} for i, h in enumerate(range(12, 24))]


def test_classify_fog_and_clear():
    rows = _day("2025-01-10", fog_hours=6) + _day("2025-01-11", fog_hours=5) + _day("2025-01-12") \
        + _day("2025-01-13", wind="16.00")
    fog, clear = p.classify(rows)
    assert fog == ["2025-01-10"] and clear == ["2025-01-12"]


def test_pick_matches_months_and_is_repeatable():
    fog = ["2025-01-10", "2025-02-10", "2025-03-10"]
    clear = ["2024-01-05", "2024-02-05", "2025-02-06"]      # no clear March day
    a = p.pick(fog, clear, 3)
    assert a == p.pick(fog, clear, 3)
    fogs, clears = a
    assert len(fogs) == 2 and "2025-03-10" not in fogs
    assert sorted(c[5:7] for c in clears) == sorted(f[5:7] for f in fogs)
