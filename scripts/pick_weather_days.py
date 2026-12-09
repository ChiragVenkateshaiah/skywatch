#!/usr/bin/env python3
"""Pick the days of the second weather experiment from a METAR CSV (IEM format) — by rule, not by hand.

Fog day: IFR/LIFR in at least 6 busy hours (12-02 UTC, KATL's arrival hours).
Clear day: no MVFR/IFR/LIFR and no wind >= 15 kt (gust >= 25) in any busy hour.
A fixed seed draws N fog days; for each, one clear day of the **same calendar month** (so season
does not stand in for weather). Days before 2024-01-01 or after `--until` are not used.

    python scripts/pick_weather_days.py metar_2024_2026.csv --n 20
"""
from __future__ import annotations

import argparse
import collections
import csv
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metar_local as m  # noqa: E402


def classify(rows) -> tuple[list[str], list[str]]:
    """(fog days, clear days) from METAR rows with valid, vsby, sky*, sknt, gust."""
    fog, bad, seen = collections.defaultdict(set), set(), collections.defaultdict(set)
    for r in rows:
        d, t = r["valid"].split(" ")
        h = int(t[:2])
        if not (h >= 12 or h <= 2):
            continue
        seen[d].add(h)
        cat = m.flight_category(m._num(r["vsby"]), m.ceiling_ft(r))
        if cat in ("IFR", "LIFR"):
            fog[d].add(h)
        if cat != "VFR" or m._num(r["sknt"]) >= 15 or m._num(r["gust"]) >= 25:
            bad.add(d)
    full = {d for d, hs in seen.items() if len(hs) >= 12}     # skip days with big METAR gaps
    return (sorted(d for d in full if len(fog[d]) >= 6), sorted(full - bad))


def pick(fog: list[str], clear: list[str], n: int, seed: int = 42) -> tuple[list[str], list[str]]:
    rng = random.Random(seed)
    free = set(clear)
    fogs, clears = [], []
    for d in rng.sample(fog, len(fog)):
        same_month = sorted(c for c in free if c[5:7] == d[5:7])
        if not same_month:
            continue
        c = rng.choice(same_month)
        free.discard(c)
        fogs.append(d)
        clears.append(c)
        if len(fogs) == n:
            break
    return sorted(fogs), sorted(clears)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", type=Path)
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--until", default="2026-11-30")
    a = ap.parse_args()
    with open(a.csv) as f:
        rows = [r for r in csv.DictReader(f) if "2024-01-01" <= r["valid"][:10] <= a.until]
    fog, clear = classify(rows)
    fogs, clears = pick(fog, clear, a.n)
    print(f"# eligible: {len(fog)} fog days, {len(clear)} clear days")
    print("fog=" + ",".join(fogs))
    print("clear=" + ",".join(clears))
    return 0


if __name__ == "__main__":
    sys.exit(main())
