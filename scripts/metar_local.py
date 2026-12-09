#!/usr/bin/env python3
"""SkyWatch weather, step 0 — download KATL METAR history and profile the weather mix.

Run OFF Databricks (like backfill_local.py). Source: the Iowa Environmental Mesonet ASOS archive
(free, no key; cite "Iowa State University, Iowa Environmental Mesonet"). aviationweather.gov
cannot serve history, so it is the live source only (docs/WEATHER_PLAN.md §2).

    python scripts/metar_local.py --dates 2026-07-01,2026-08-01,2026-09-01 --out _metar

One CSV per day is cached in --out; the profile prints the flight-category mix per day.
`--emit-sql FILE` also writes a CREATE OR REPLACE TABLE statement for skywatch.stream.silver_metar
(run it on the warehouse; ~170 rows, so no file upload is needed).
"""
from __future__ import annotations

import argparse
import csv
import io
import math
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

IEM = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
UA = "skywatch-portfolio/0.1 (+https://github.com/ChiragVenkateshaiah/skywatch)"
FIELDS = ["tmpf", "vsby", "drct", "sknt", "gust", "skyc1", "skyc2", "skyc3", "skyc4",
          "skyl1", "skyl2", "skyl3", "skyl4", "wxcodes", "metar"]
CLEAR_CEILING_FT = 99999.0   # "no ceiling": a large number, not NaN


def _num(v: str) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return math.nan


def ceiling_ft(row: dict) -> float:
    """Lowest broken or overcast (or vertical-visibility) layer in feet; CLEAR_CEILING_FT if none."""
    best = CLEAR_CEILING_FT
    for i in range(1, 5):
        if row.get(f"skyc{i}") in ("BKN", "OVC", "VV"):
            h = _num(row.get(f"skyl{i}"))
            if not math.isnan(h):
                best = min(best, h)
    return best


def flight_category(vis_sm: float, ceil_ft: float) -> str:
    """FAA categories: LIFR <1 sm or <500 ft; IFR <3 sm or <1000 ft; MVFR <=5 sm or <=3000 ft."""
    if math.isnan(vis_sm):
        return "UNK"
    if vis_sm < 1 or ceil_ft < 500:
        return "LIFR"
    if vis_sm < 3 or ceil_ft < 1000:
        return "IFR"
    if vis_sm <= 5 or ceil_ft <= 3000:
        return "MVFR"
    return "VFR"


def components(wind_dir: float, wind_kt: float, runway_hdg: float) -> tuple[float, float]:
    """(headwind, crosswind magnitude) in kt for one runway heading; calm/variable gives (0, 0)."""
    if math.isnan(wind_dir) or math.isnan(wind_kt):
        return 0.0, 0.0
    a = math.radians(wind_dir - runway_hdg)
    return wind_kt * math.cos(a), abs(wind_kt * math.sin(a))


def fetch_day(station: str, day: date) -> list[dict]:
    q = [("station", station), ("year1", (day - timedelta(1)).year), ("month1", (day - timedelta(1)).month), ("day1", (day - timedelta(1)).day),
         ("year2", (day + timedelta(1)).year), ("month2", (day + timedelta(1)).month),
         ("day2", (day + timedelta(1)).day), ("tz", "Etc/UTC"), ("format", "onlycomma"),
         ("latlon", "no"), ("missing", "M"), ("trace", "T"), ("direct", "no"),
         ("report_type", 3), ("report_type", 4)] + [("data", f) for f in FIELDS]
    req = Request(f"{IEM}?{urlencode(q)}", headers={"User-Agent": UA})
    for wait in (0, 20, 60, 120):          # IEM answers 429 when asked too fast: back off, then retry
        time.sleep(wait)
        try:
            raw = urlopen(req, timeout=60).read().decode()
            break
        except HTTPError as e:
            if e.code != 429:
                raise
    else:
        raise RuntimeError("IEM kept answering 429 (Too Many Requests); try again later")
    # keep the last 3 h of the previous day too: Gold has a few 23:5x reports of the day before
    lo = (datetime.combine(day, datetime.min.time()) - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M")
    rows = [r for r in csv.DictReader(io.StringIO(raw)) if lo <= r["valid"] < f"{(day + timedelta(1)).isoformat()} 00:00"]
    for r in rows:
        r["ceiling_ft"] = ceiling_ft(r)
        r["category"] = flight_category(_num(r["vsby"]), r["ceiling_ft"])
    return rows


def profile(day: date, rows: list[dict]) -> str:
    rows = [r for r in rows if r["valid"].startswith(day.isoformat())]   # the padding is not part of the day
    n = len(rows)
    cats = {c: sum(r["category"] == c for r in rows) for c in ("VFR", "MVFR", "IFR", "LIFR", "UNK")}
    wind = [_num(r["sknt"]) for r in rows if not math.isnan(_num(r["sknt"]))]
    gust = [_num(r["gust"]) for r in rows if not math.isnan(_num(r["gust"]))]
    vis = [_num(r["vsby"]) for r in rows if not math.isnan(_num(r["vsby"]))]
    precip = sum(any(t in (r["wxcodes"] or "") for t in ("RA", "SN", "DZ", "TS", "SH")) for r in rows)
    mix = " ".join(f"{k}={v}" for k, v in cats.items() if v)
    return (f"{day}  reports={n:3d}  {mix:<28}  wind max={max(wind, default=0):4.0f} kt  "
            f"gusts={len(gust):2d} (max {max(gust, default=0):.0f})  min vis={min(vis, default=math.nan):4.1f} sm  "
            f"precip reports={precip}")


def _q(v: str) -> str:
    return "'" + (v or "").replace("'", "''") + "'"


def _n(v: float) -> str:
    return "CAST(NULL AS DOUBLE)" if math.isnan(v) else repr(float(v))


def to_sql(rows: list[dict], table: str = "skywatch.stream.silver_metar") -> str:
    """CREATE OR REPLACE TABLE from METAR rows (one row per report; missing values are NULL)."""
    vals = []
    for r in rows:
        precip = int(any(t in (r["wxcodes"] or "") for t in ("RA", "SN", "DZ", "TS", "SH", "GR", "PL")))
        vals.append(
            f"(CAST({_q(r['valid'])} AS TIMESTAMP), {_n(_num(r['drct']))}, {_n(_num(r['sknt']))}, "
            f"{_n(_num(r['gust']))}, {_n(_num(r['vsby']))}, {_n(float(r['ceiling_ft']))}, "
            f"{_q(r['category'])}, {precip}, {_q(r['metar'])})")
    cols = "obs_ts, wind_dir_deg, wind_kt, gust_kt, vis_sm, ceiling_ft, flight_category, precip, raw"
    return (f"CREATE OR REPLACE TABLE {table} AS\nSELECT * FROM VALUES\n  " + ",\n  ".join(vals)
            + f"\nAS t({cols})")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dates", required=True, help="comma-separated YYYY-MM-DD")
    ap.add_argument("--station", default="ATL", help="IEM station id (ATL for KATL)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--emit-sql", type=Path, help="also write a CREATE OR REPLACE TABLE statement here")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    allrows: list[dict] = []
    for d in a.dates.split(","):
        day = date.fromisoformat(d.strip())
        rows = fetch_day(a.station, day)
        if rows:
            with open(a.out / f"metar_{a.station}_{day}.csv", "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
        allrows += rows
        print(profile(day, rows), flush=True)
        time.sleep(10)                     # be polite to a free service
    if a.emit_sql:
        a.emit_sql.write_text(to_sql(allrows))
        print(f"wrote {a.emit_sql} ({len(allrows)} reports)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
