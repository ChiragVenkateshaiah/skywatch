"""Print USABLE / THIN for every touchdown day of a schema (docs/DATA_SCALEUP_PLAN.md §3 rule 3).

Read-only: one SQL statement on the warehouse (the same filters as the experiment runner), then
`lib/dq.py` decides. Use it after every gold build and before any experiment on new days.

    .venv/bin/python scripts/day_quality.py [--schema skywatch.stream] [--only-thin]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import dbx  # noqa: E402
from lib import dq  # noqa: E402

WAREHOUSE = "8fd481cbf45ac93e"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--schema", default="skywatch.stream")
    ap.add_argument("--profile", default="skywatch")
    ap.add_argument("--min-touchdowns", type=int, default=20, help="ignore days with fewer touchdowns (spill-over dates)")
    ap.add_argument("--only-thin", action="store_true")
    args = ap.parse_args()
    counts = dbx.Workspace(args.profile).sql(
        WAREHOUSE, dq.day_counts_sql(args.schema, args.min_touchdowns),
        numeric={"training_rows", "touchdowns", "confirmed"})
    table = dq.classify_days(counts)
    shown = table[table.status == dq.THIN] if args.only_thin else table
    for r in shown.itertuples():
        print(f"{r.day}  {r.status:6}  rows {r.training_rows:>6,}  confirmed {r.confirmed_share:6.1%}"
              + (f"  — {r.reason}" if r.reason else ""))
    n_thin = int((table.status == dq.THIN).sum())
    print(f"\n{len(table)} days: {len(table) - n_thin} usable, {n_thin} thin ({args.schema})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
