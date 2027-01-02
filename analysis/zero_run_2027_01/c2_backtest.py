"""Historical-replay C2 backtest of the M3 warning rule (docs/GATE_C_DEFINITION.md). Read-only data; no job run.
Model 2's served champion is a (weekday, slot) climatology (registry: mode=climatology, method=climatological_mean), so a forecast at issue slot s on day D with
weekday w is profile[(w, s..s+3)] whatever happened that day. Two profile variants: in_sample (all 38 usable days, as approved) and lodo (the evaluated day left out)."""
import datetime as dt, json, math, subprocess, sys, types
import numpy as np, pandas as pd
sys.path.insert(0, "/tmp/claude-0/s/722620031703/scratchpad/wt_gb/src")
from lib import warning_rule as wr
src = open("/tmp/claude-0/s/722620031703/scratchpad/wt_trial/src/demand_lib.py").read().replace("# COMMAND ----------", "")
m = types.ModuleType("demand_lib"); exec(compile(src, "demand_lib.py", "exec"), m.__dict__)
WH = open("/tmp/claude-0/s/722620031703/scratchpad/eval/wh.txt").read().strip()
def query(sql):
    r = json.loads(subprocess.run(["/opt/dbcli/databricks", "api", "post", "/api/2.0/sql/statements", "--json", json.dumps({"warehouse_id": WH, "statement": sql, "wait_timeout": "50s"})], capture_output=True, text=True).stdout)
    assert r["status"]["state"] == "SUCCEEDED", r["status"]
    cols = [c["name"] for c in r["manifest"]["schema"]["columns"]]
    return pd.DataFrame(r["result"]["data_array"], columns=cols)
demand = query("SELECT d.bin_date, d.bin_start_ts, d.arrivals, d.hour_utc, d.dow FROM skywatch.stream.gold_demand_15m d JOIN skywatch.stream.gold_day_quality q ON q.day = d.bin_date WHERE q.usable AND d.apt_icao = 'KATL'")
demand["arrivals"] = demand["arrivals"].astype(float); demand["hour_utc"] = demand["hour_utc"].astype(int); demand["dow"] = demand["dow"].astype(int)
demand["bin_date"] = pd.to_datetime(demand["bin_date"]).dt.date; demand["bin_start_ts"] = pd.to_datetime(demand["bin_start_ts"]).dt.tz_localize(None)
frames = m.to_day_frames(demand); days = sorted(frames)
print("usable days with demand rows:", len(days), days[0], days[-1])
H = 4
def profile(use):
    p = {}
    for d in use:
        fr, dw = frames[d], int(frames[d]["dow"].iloc[0])
        for s, a in zip(fr["slot"], fr["arrivals"]):
            p.setdefault((dw, s), []).append(float(a)); p.setdefault(("*", s), []).append(float(a))
    return {k: float(np.nanmean(v)) for k, v in p.items() if not np.all(np.isnan(v))}
Z90 = 1.2815515655446004
def run_day(d, prof, aar):
    fr = frames[d]; dw = int(fr["dow"].iloc[0]); base = dt.datetime.combine(d, dt.time(0, 0))
    actual = {base + dt.timedelta(minutes=15 * s): (0.0 if np.isnan(a) else float(a)) for s, a in zip(fr["slot"], fr["arrivals"])}   # a bin with no touchdown row is zero arrivals
    runs = []
    for s in range(0, 96 - H + 1):
        mus = [prof.get((dw, s + i), prof.get(("*", s + i), 0.0)) for i in range(H)]
        runs.append({"scored_at": base + dt.timedelta(minutes=15 * s), "bins": [{"bin_start": base + dt.timedelta(minutes=15 * (s + i)), "mean": mu, "q90": mu + Z90 * math.sqrt(max(mu, 1.0))} for i, mu in enumerate(mus)]})
    return wr.replay(runs, actual, aar, days=1), actual
def lead_min(note, actual, cap):
    later = [b for b in note.window_bins if b > note.at and actual.get(b, 0) > cap]
    return (min(later) - note.at).total_seconds() / 60 if later else None
AARS = [60, 80, 90, 100, 110, 120, 130]
full = profile(days); rows = []; perday = {}
for variant in ("in_sample", "lodo"):
    for aar in AARS:
        recs = []
        for d in days:
            prof = full if variant == "in_sample" else profile([x for x in days if x != d])
            out, actual = run_day(d, prof, aar); j = out["judged"]; cap = wr.capacity_per_bin(aar)
            leads = [lead_min(n, actual, cap) for n in out["notifications"]]
            recs.append({"day": d, "notes": j["n_notifications"], "true": j["true"], "false": j["false"], "unjudged": j["unjudged"], "overloads": j["n_overloads"], "caught": j["caught"], "leads": [x for x in leads if x is not None]})
        perday[(variant, aar)] = recs
def summarise(recs):
    T, F, O, C, N = (sum(r[k] for r in recs) for k in ("true", "false", "overloads", "caught", "notes"))
    leads = [x for r in recs for x in r["leads"]]
    return {"days": len(recs), "overload_bins": O, "days_with_overload": sum(1 for r in recs if r["overloads"]), "notifications": N, "precision": T / (T + F) if T + F else None, "recall": C / O if O else None,
            "false_per_day": F / len(recs), "median_lead_min": float(np.median(leads)) if leads else None}
rng = np.random.default_rng(0)
for (variant, aar), recs in perday.items():
    s = summarise(recs); p_b, r_b = [], []
    for _ in range(2000):
        pick = [recs[i] for i in rng.integers(0, len(recs), len(recs))]; q = summarise(pick)
        if q["precision"] is not None: p_b.append(q["precision"])
        if q["recall"] is not None: r_b.append(q["recall"])
    ci = lambda x: (round(float(np.percentile(x, 2.5)), 3), round(float(np.percentile(x, 97.5)), 3)) if len(x) > 50 else None
    rows.append({"source": "historical replay, " + ("in-sample" if variant == "in_sample" else "leave-one-day-out"), "aar": aar, **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()}, "precision_ci95_by_day": ci(p_b), "recall_ci95_by_day": ci(r_b)})
out = pd.DataFrame(rows); pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(out.to_string(index=False)); out.to_pickle("c2_backtest.pkl")
# what the warning is: the same (weekday, slot) every week?
starts = {}
for d in days:
    o, _ = run_day(d, full, 90)
    for n in o["notifications"]:
        starts.setdefault((int(frames[d]["dow"].iloc[0]), (n.at.hour * 60 + n.at.minute) // 15), 0); starts[(int(frames[d]["dow"].iloc[0]), (n.at.hour * 60 + n.at.minute) // 15)] += 1
print("\nAAR 90 in-sample: distinct (weekday, slot) start points:", len(starts), "| total starts:", sum(starts.values()), "| starts at points that fired on at least 2 different days:", sum(v for v in starts.values() if v >= 2))
