"""scripts/metar_local.py: flight category, ceiling and wind components (pure functions)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import metar_local as m  # noqa: E402


def test_flight_category_boundaries():
    assert m.flight_category(10, m.CLEAR_CEILING_FT) == "VFR"
    assert m.flight_category(5, m.CLEAR_CEILING_FT) == "MVFR"
    assert m.flight_category(10, 3000) == "MVFR"
    assert m.flight_category(2.9, m.CLEAR_CEILING_FT) == "IFR"
    assert m.flight_category(10, 900) == "IFR"
    assert m.flight_category(0.5, m.CLEAR_CEILING_FT) == "LIFR"
    assert m.flight_category(10, 400) == "LIFR"
    assert m.flight_category(math.nan, 5000) == "UNK"


def test_ceiling_is_the_lowest_broken_or_overcast_layer():
    row = {"skyc1": "FEW", "skyl1": "800", "skyc2": "BKN", "skyl2": "2500", "skyc3": "OVC", "skyl3": "4000",
           "skyc4": "M", "skyl4": "M"}
    assert m.ceiling_ft(row) == 2500            # FEW does not make a ceiling
    assert m.ceiling_ft({"skyc1": "CLR", "skyl1": "M"}) == m.CLEAR_CEILING_FT
    assert m.ceiling_ft({"skyc1": "VV", "skyl1": "200"}) == 200


def test_wind_components():
    head, cross = m.components(270, 10, 270)
    assert round(head, 1) == 10 and round(cross, 1) == 0
    head, cross = m.components(180, 10, 270)    # wind from the south, runway 27: pure crosswind
    assert round(head, 1) == 0 and round(cross, 1) == 10
    head, _ = m.components(90, 10, 270)         # tailwind is negative
    assert round(head, 1) == -10
    assert m.components(math.nan, 5, 270) == (0.0, 0.0)


def test_to_sql_makes_nulls_and_escapes_quotes():
    row = {"valid": "2026-11-01 12:52", "drct": "M", "sknt": "10.00", "gust": "M", "vsby": "10.00",
           "ceiling_ft": 99999.0, "category": "VFR", "wxcodes": "-RA", "metar": "KATL 011252Z O'NEIL"}
    sql = m.to_sql([row])
    assert "CAST(NULL AS DOUBLE)" in sql and "O''NEIL" in sql and "'VFR', 1," in sql
    assert sql.startswith("CREATE OR REPLACE TABLE skywatch.stream.silver_metar")
