"""Plan step 3b: the chance-pass rate of each Arc 2 template's frozen rule, from the finished Arc 1 results.

Reads two small results tables (mae per day, arm, seed) with the Databricks SQL API, builds each day's
paired gain of the candidate arm over the baseline, then runs the sign-flip test in
`lib/agent_ml/chance.py`. Needs the CLI login and a running warehouse; changes nothing.

    .venv/bin/python scripts/agent_ml_chance.py [--sims 5000] [--limit 0.10]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import dbx  # noqa: E402
from lib.agent_ml import chance, policy  # noqa: E402
from lib.experiments import rules  # noqa: E402

WAREHOUSE = "8fd481cbf45ac93e"
# template -> (results table of the Arc 1 experiment that the template was copied from, candidate arm)
SOURCES = {"weather_fog": "skywatch.ml.weather_exp2_runner", "weather_prod": "skywatch.ml.weather_exp4_runner"}


def gains_from(ws: dbx.Workspace, table: str, tpl: policy.Template) -> dict[str, float]:
    df = ws.sql(WAREHOUSE, f"SELECT day, arm, avg(mae) AS mae FROM {table} GROUP BY day, arm", numeric={"mae"})
    mae = df.pivot(index="day", columns="arm", values="mae")
    base, cand = tpl.exp.baseline, tpl.candidate_arm
    return ((mae[base] - mae[cand]) / mae[base]).to_dict()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sims", type=int, default=5000)
    ap.add_argument("--limit", type=float, default=0.10, help="largest acceptable chance of one false pass in the budget")
    ap.add_argument("--profile", default="skywatch")
    args = ap.parse_args()
    ws = dbx.Workspace(args.profile)
    for key, table in SOURCES.items():
        tpl = policy.load_template(ROOT / "experiments" / "_templates" / f"{key}.yml")
        gains = gains_from(ws, table, tpl)
        ok, line = rules.evaluate(chance.clauses_for(tpl, 1), gains, tpl.exp.groups)
        print(f"\n== {key}  ({len(gains)} days, results from {table})")
        print(f"observed, rule for proposal 1: {'CONFIRMED' if ok else 'NOT CONFIRMED'} | {line}")
        rows = chance.chance_table(tpl, gains, max_n=8, sims=args.sims)
        cum = chance.cumulative(rows)
        print(" n | mean-gain bar | chance of a pass (null) | P(>=1 false pass in first n)")
        for r, c in zip(rows, cum):
            bar = "—" if r.bar is None else f"{r.bar:.1%}"
            print(f"{r.n:>2} | {bar:>13} | {r.p:>23.2%} | {c:>6.1%}")
        print(f"largest budget with P(>=1 false pass) <= {args.limit:.0%}: {chance.largest_budget(rows, args.limit)} proposals")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
