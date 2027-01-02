"""Extract one adsb.lol history day (split tar of readsb trace files) into compact parquet, off-platform.

    python3 -I scripts/extract_adsblol_day.py --day 2026.12.07 --src /path/to/dir_with_tar_parts --out /path/to/out [--workers 4] [--limit N]

Writes  <out>/<day>/positions.parquet  (silver-shaped rows within --radius-nm, one per aircraft per minute)
        <out>/<day>/far_ring.parquet   (per minute and ring 120-400 nm: aircraft, heading toward the airport)
        <out>/<day>/summary.json       (counts, timing; no aircraft identifiers)
Data: adsb.lol (ODbL, https://www.adsb.lol). Only compact derived tables are written; the archive itself is not kept in the repo.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
import time
from functools import partial
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lib import trace_extract as te  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", required=True, help="YYYY.MM.DD")
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--apt-lat", type=float, default=33.6407)
    ap.add_argument("--apt-lon", type=float, default=-84.4277)
    ap.add_argument("--apt-icao", default="KATL")
    ap.add_argument("--radius-nm", type=float, default=120.0)
    ap.add_argument("--far-nm", type=float, default=400.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--variant", default="prod", choices=["prod", "staging"])
    ap.add_argument("--limit", type=int, default=0, help="stop after N trace files (for trials)")
    a = ap.parse_args(argv)
    apt = (a.apt_lat, a.apt_lon)
    parts = sorted(Path(a.src).glob(f"v{a.day}-planes-readsb-{a.variant}-0.tar.*"))
    if not parts:
        sys.exit(f"no tar parts for {a.day} in {a.src}")
    day0 = pd.Timestamp(a.day.replace(".", "-"))
    day1 = day0 + pd.Timedelta(days=1)
    t0 = time.time()
    fn = partial(te.process_member, apt=apt, radius_nm=a.radius_nm, far_nm=a.far_nm, apt_icao=a.apt_icao)
    rows, far = [], te.FarRingCounts(apt)
    n = n_near = n_err = 0

    def members():
        for k, m in enumerate(te.iter_trace_members(parts)):
            if a.limit and k >= a.limit:
                return
            yield m

    with mp.Pool(a.workers) as pool:
        for res in pool.imap_unordered(fn, members(), chunksize=64):
            n += 1
            if res.get("error"):
                n_err += 1
            if res["rows"] is not None:
                n_near += 1
                rows.append(res["rows"])
            if res["far"] is not None:
                far.add_points(*res["far"])
            if n % 20000 == 0:
                print(f"{n} traces, {n_near} near, {n_err} unreadable, {time.time() - t0:.0f}s", flush=True)
    pos = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    if len(pos):
        pos = pos[(pos["snapshot_ts"] >= day0) & (pos["snapshot_ts"] < day1)].sort_values(["snapshot_ts", "icao"]).reset_index(drop=True)
    ff = far.frame()
    if len(ff):
        ff = ff[(ff["minute"] >= day0) & (ff["minute"] < day1)].reset_index(drop=True)
    out = Path(a.out) / a.day
    out.mkdir(parents=True, exist_ok=True)
    pos.to_parquet(out / "positions.parquet", index=False)
    ff.to_parquet(out / "far_ring.parquet", index=False)
    summary = {"day": a.day, "traces_read": n, "traces_unreadable": n_err, "traces_within_radius": n_near, "position_rows": int(len(pos)),
               "aircraft_within_radius": int(pos["icao"].nunique()) if len(pos) else 0, "far_ring_rows": int(len(ff)), "radius_nm": a.radius_nm,
               "seconds": round(time.time() - t0, 1), "limit": a.limit, "source": "adsb.lol history (ODbL)"}
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
