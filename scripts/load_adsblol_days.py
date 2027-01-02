"""Stage extracted adsb.lol days in a Unity Catalog Volume and load them into Delta tables (idempotent per day).

    DATABRICKS_HOST=... DATABRICKS_TOKEN=... python3 -I scripts/load_adsblol_days.py --out /path/to/extract_out --days 2026.12.07 ... --warehouse-id ID

Tables (schema skywatch.adsblol, separate from skywatch.stream: one source per experiment):
  positions_1m   one row per aircraft per minute within the extract radius (silver-shaped) + day
  far_ring_1m    per minute and ring: aircraft, heading toward the airport
  day_manifest   one row per loaded day (counts, extractor, source, licence note)
A day already in day_manifest is skipped. Row counts are compared with the parquet before the manifest row is written.
Data: adsb.lol (ODbL). Contains information from adsb.lol.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lib import trace_extract as te  # noqa: E402

CLI = "/opt/dbcli/databricks"
CAT, SCH = "skywatch", "adsblol"
VOL = f"/Volumes/{CAT}/{SCH}/stage"
EXTRACTOR = "trace_extract v1 (feat/adsblol-extract)"


def sql(stmt: str, wh: str, wait="50s"):
    out = subprocess.run([CLI, "api", "post", "/api/2.0/sql/statements", "--json", json.dumps({"warehouse_id": wh, "statement": stmt, "wait_timeout": wait})], capture_output=True, text=True).stdout
    r = json.loads(out)
    st = r["status"]
    if st["state"] != "SUCCEEDED":
        raise RuntimeError(f"{st['state']}: {(st.get('error') or {}).get('message', '')[:400]}\n{stmt[:200]}")
    return (r.get("result") or {}).get("data_array") or []


def cli(*args):
    r = subprocess.run([CLI, *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-400:])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--days", nargs="+", required=True)
    ap.add_argument("--warehouse-id", required=True)
    a = ap.parse_args(argv)
    wh = a.warehouse_id
    t = f"{CAT}.{SCH}"
    sql(f"CREATE SCHEMA IF NOT EXISTS {t} COMMENT 'adsb.lol archive pilot (ODbL). Separate from skywatch.stream. Compact derived tables only.'", wh)
    sql(f"""CREATE TABLE IF NOT EXISTS {t}.day_manifest (day DATE, source STRING, extractor STRING, traces_read BIGINT, traces_unreadable BIGINT, aircraft_within_radius BIGINT,
            position_rows BIGINT, rows_before_lean BIGINT, profile STRING, far_ring_rows BIGINT, radius_nm DOUBLE, loaded_at TIMESTAMP, licence STRING)""", wh)
    for day in a.days:
        d = Path(a.out) / day
        s = json.loads((d / "summary.json").read_text())
        iso = day.replace(".", "-")
        if sql(f"SELECT count(*) FROM {t}.day_manifest WHERE day = DATE'{iso}'", wh)[0][0] != "0":
            print(day, "already loaded, skipped")
            continue
        cli("fs", "mkdir", f"dbfs:{VOL}/{day}")
        full = pd.read_parquet(d / "positions.parquet")
        lean = te.lean_positions(full)
        lean = lean.astype({"snapshot_ts": "datetime64[us]"})                       # Spark cannot read nanosecond parquet timestamps
        lean.to_parquet(d / "positions_lean.parquet", index=False, compression="zstd")
        far_df = pd.read_parquet(d / "far_ring.parquet").astype({"minute": "datetime64[us]"})
        far_df.to_parquet(d / "far_ring_us.parquet", index=False)
        for f in ("positions_lean.parquet", "far_ring_us.parquet", "summary.json"):
            cli("fs", "cp", "--overwrite", str(d / f), f"dbfs:{VOL}/{day}/{f}")
        pos_n = len(lean)
        far_n = len(far_df)
        sql(f"CREATE TABLE IF NOT EXISTS {t}.positions_1m USING DELTA AS SELECT DATE'{iso}' AS day, * FROM parquet.`{VOL}/{day}/positions_lean.parquet` WHERE 1 = 0", wh)
        sql(f"CREATE TABLE IF NOT EXISTS {t}.far_ring_1m USING DELTA AS SELECT DATE'{iso}' AS day, * FROM parquet.`{VOL}/{day}/far_ring_us.parquet` WHERE 1 = 0", wh)
        sql(f"DELETE FROM {t}.positions_1m WHERE day = DATE'{iso}'", wh)
        sql(f"DELETE FROM {t}.far_ring_1m WHERE day = DATE'{iso}'", wh)
        sql(f"INSERT INTO {t}.positions_1m SELECT DATE'{iso}' AS day, * FROM parquet.`{VOL}/{day}/positions_lean.parquet`", wh, "50s")
        sql(f"INSERT INTO {t}.far_ring_1m SELECT DATE'{iso}' AS day, * FROM parquet.`{VOL}/{day}/far_ring_us.parquet`", wh)
        got_p = int(sql(f"SELECT count(*) FROM {t}.positions_1m WHERE day = DATE'{iso}'", wh)[0][0])
        got_f = int(sql(f"SELECT count(*) FROM {t}.far_ring_1m WHERE day = DATE'{iso}'", wh)[0][0])
        if (got_p, got_f) != (pos_n, far_n):
            sys.exit(f"{day}: row counts differ (table {got_p}/{got_f} vs file {pos_n}/{far_n}); manifest row NOT written")
        sql(f"""INSERT INTO {t}.day_manifest VALUES (DATE'{iso}', 'adsb.lol history (planes-readsb-prod)', '{EXTRACTOR}', {s['traces_read']}, {s['traces_unreadable']}, {s['aircraft_within_radius']},
                {pos_n}, {len(full)}, 'lean', {s['far_ring_rows']}, {s['radius_nm']}, current_timestamp(), 'ODbL: contains information from adsb.lol')""", wh)
        cli("fs", "rm", "--recursive", f"dbfs:{VOL}/{day}")                       # staged copies are not kept: the tables are the store
        print(day, "loaded", got_p, "position rows,", got_f, "far-ring rows")


if __name__ == "__main__":
    main()
