"""Step 0: partial pooling of the weekday profile (docs/PARTIAL_POOLING_2027-01.md). Nested leave-one-day-out; k chosen inside each training set. Read-only data."""
import sys, types, json, subprocess
import numpy as np, pandas as pd
srcd = open("/tmp/claude-0/s/722620031703/scratchpad/wt_trial/src/demand_lib.py").read().replace("# COMMAND ----------", "")
m = types.ModuleType("demand_lib"); exec(compile(srcd, "demand_lib.py", "exec"), m.__dict__)
WH = open("/tmp/claude-0/s/722620031703/scratchpad/eval/wh.txt").read().strip()
r = json.loads(subprocess.run(["/opt/dbcli/databricks","api","post","/api/2.0/sql/statements","--json",json.dumps({"warehouse_id":WH,"statement":"SELECT d.bin_date, d.bin_start_ts, d.arrivals, d.hour_utc, d.dow FROM skywatch.stream.gold_demand_15m d JOIN skywatch.stream.gold_day_quality q ON q.day = d.bin_date WHERE q.usable AND d.apt_icao = 'KATL'","wait_timeout":"50s"})],capture_output=True,text=True).stdout)
demand = pd.DataFrame(r["result"]["data_array"], columns=[c["name"] for c in r["manifest"]["schema"]["columns"]])
demand["arrivals"]=demand["arrivals"].astype(float); demand["hour_utc"]=demand["hour_utc"].astype(int); demand["dow"]=demand["dow"].astype(int)
demand["bin_date"]=pd.to_datetime(demand["bin_date"]).dt.date; demand["bin_start_ts"]=pd.to_datetime(demand["bin_start_ts"]).dt.tz_localize(None)
dfr = m.to_day_frames(demand); days = sorted(dfr); N = len(days)
A = np.vstack([dfr[d]["arrivals"].to_numpy(float) for d in days]); dow = np.array([int(dfr[d]["dow"].iloc[0]) for d in days]); Z = np.nan_to_num(A, nan=0.0)
KS = [1, 2, 4, 8, 16, 32]
def stats(use, w):
    sub = A[use]; pooled = np.nanmean(sub, axis=0); pooled = np.where(np.isnan(pooled), 0.0, pooled)
    sel = sub[dow[use] == w]; n = (~np.isnan(sel)).sum(axis=0); mw = np.where(n > 0, np.nanmean(np.where(np.isnan(sel), np.nan, sel), axis=0) if len(sel) else np.nan, np.nan)
    return pooled, mw, n
def pred(use, w, kind, k=None):
    pooled, mw, n = stats(use, w)
    if kind == "P": return pooled
    if kind == "W": return np.where(n > 0, mw, pooled)
    return np.where(n > 0, (n * np.nan_to_num(mw) + k * pooled) / (n + k), pooled)
import warnings; warnings.filterwarnings("ignore")
rows = []; chosen = []
for t in range(N):
    train = [i for i in range(N) if i != t]
    inner = {k: np.mean([np.abs(pred([x for x in train if x != j], dow[j], "S", k) - Z[j]).mean() for j in train]) for k in KS}
    kbest = min(inner, key=inner.get); chosen.append(kbest)
    rows.append({"day": days[t], "dow": dow[t], "P": np.abs(pred(train, dow[t], "P") - Z[t]).mean(), "W": np.abs(pred(train, dow[t], "W") - Z[t]).mean(), "S": np.abs(pred(train, dow[t], "S", kbest) - Z[t]).mean(), "k": kbest})
R = pd.DataFrame(rows); R.to_pickle("pooling_results.pkl")
print("overall MAE per quarter-hour (mean of 38 day-MAEs): P %.4f | W %.4f | S %.4f" % (R.P.mean(), R.W.mean(), R.S.mean()))
print("S vs P: %.2f %% lower | S vs W: %.2f %% lower" % (100 * (1 - R.S.mean() / R.P.mean()), 100 * (1 - R.S.mean() / R.W.mean())))
print("days S beats P: %d of %d | S beats W: %d of %d | P beats W: %d of %d" % ((R.S < R.P).sum(), N, (R.S < R.W).sum(), N, (R.P < R.W).sum(), N))
print("chosen k counts:", pd.Series(chosen).value_counts().sort_index().to_dict())
g = R.groupby("dow")[["P", "W", "S"]].mean().round(3); g["S_vs_W_%"] = (100 * (1 - g.S / g.W)).round(1); g["S_vs_P_%"] = (100 * (1 - g.S / g.P)).round(1); g["n_days"] = R.groupby("dow").size()
print("\nby weekday (Spark dow 1=Sunday):"); print(g.to_string())
a1 = (1 - R.S.mean() / R.P.mean()) >= 0.02; a2 = (R.S < R.P).sum() >= 20; a3 = bool(((g.S / g.W) - 1 <= 0.01).all())
print("\nBARS: A1 (S >= 2%% better than P): %s | A2 (S better than P on >= 20 of 38 days): %s | A3 (S not worse than W by >1%% in any weekday group): %s | ALL MET: %s" % (a1, a2, a3, bool(a1 and a2 and a3)))
