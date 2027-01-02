"""Nested leave-one-day-out backtest of the stacked Model 2 v2 (docs/STACKED_MODEL2_PLAN.md). Read-only data; no job run. Bars are evaluated in code exactly as written there."""
import datetime as dt, json, math, subprocess, sys, types
import numpy as np, pandas as pd, joblib
sys.path.insert(0, "/tmp/claude-0/s/722620031703/scratchpad/wt_st/src"); sys.path.insert(0, ".")
from lib import stacked_demand as sd
from lib import warning_rule as wr
import score_local as sl
srcd = open("/tmp/claude-0/s/722620031703/scratchpad/wt_trial/src/demand_lib.py").read().replace("# COMMAND ----------", "")
m = types.ModuleType("demand_lib"); exec(compile(srcd, "demand_lib.py", "exec"), m.__dict__)
WH = open("/tmp/claude-0/s/722620031703/scratchpad/eval/wh.txt").read().strip()
def api(method, path, body=None):
    cmd = ["/opt/dbcli/databricks", "api", method, path] + (["--json", json.dumps(body)] if body is not None else [])
    return json.loads(subprocess.run(cmd, capture_output=True, text=True).stdout)
def query(sql):
    r = api("post", "/api/2.0/sql/statements", {"warehouse_id": WH, "statement": sql, "wait_timeout": "50s", "disposition": "INLINE", "format": "JSON_ARRAY"})
    assert r["status"]["state"] == "SUCCEEDED", r["status"]
    cols = [c["name"] for c in r["manifest"]["schema"]["columns"]]; rows = list(r["result"]["data_array"]); nxt = r["result"].get("next_chunk_index"); sid = r["statement_id"]
    while nxt is not None:
        c = api("get", f"/api/2.0/sql/statements/{sid}/result/chunks/{nxt}"); rows += c["data_array"]; nxt = c.get("next_chunk_index")
    return pd.DataFrame(rows, columns=cols)
# ---- actuals and frames
demand = query("SELECT d.bin_date, d.bin_start_ts, d.arrivals, d.hour_utc, d.dow FROM skywatch.stream.gold_demand_15m d JOIN skywatch.stream.gold_day_quality q ON q.day = d.bin_date WHERE q.usable AND d.apt_icao = 'KATL'")
demand["arrivals"] = demand["arrivals"].astype(float); demand["hour_utc"] = demand["hour_utc"].astype(int); demand["dow"] = demand["dow"].astype(int)
demand["bin_date"] = pd.to_datetime(demand["bin_date"]).dt.date; demand["bin_start_ts"] = pd.to_datetime(demand["bin_start_ts"]).dt.tz_localize(None)
dfr = m.to_day_frames(demand); days = sorted(dfr)
frames = {d: (int(dfr[d]["dow"].iloc[0]), dfr[d]["arrivals"].to_numpy(float)) for d in days}
actual = {d: np.nan_to_num(frames[d][1], nan=0.0) for d in days}
# ---- feed rows, Model 1 predictions, landed labels
rows = pd.read_pickle("feed_rows.pkl"); rows["hour_utc"] = rows["snapshot_ts"].dt.hour; rows["dow"] = (rows["snapshot_ts"].dt.weekday + 1) % 7 + 1
rows["eta"] = joblib.load("champ.joblib").predict(sl.features(rows)[sl.FEATS]).clip(min=0)
rows["offset_min"] = (rows["snapshot_ts"] + pd.to_timedelta(rows["eta"], unit="m") - rows["T"]).dt.total_seconds() / 60.0
tds = query("SELECT icao, touchdown_ts FROM skywatch.stream.gold_touchdowns WHERE apt_icao = 'KATL' AND date(touchdown_ts) IN (SELECT day FROM skywatch.stream.gold_day_quality WHERE usable)")
tds["touchdown_ts"] = pd.to_datetime(tds["touchdown_ts"]).dt.tz_localize(None)
j = rows[["T", "icao"]].reset_index().merge(tds, on="icao", how="left")
j = j[(j["touchdown_ts"] >= j["T"] - pd.Timedelta(seconds=60)) & (j["touchdown_ts"] <= j["T"] + pd.Timedelta(minutes=90))]
rows["landed"] = False; rows.loc[j["index"].unique(), "landed"] = True
rows["day"] = rows["T"].dt.date; rows["cell"] = [sd.cell_of(d, a) for d, a in zip(rows["dist_to_apt_nm"], rows["alt_ft"])]
rows["keep_alt"] = ~((rows["dist_to_apt_nm"] <= 25) & (rows["alt_ft"] >= 12000))
per_day = {d: {c: (int(g["landed"].sum()), int(len(g))) for c, g in gd.groupby("cell")} for d, gd in rows.groupby("day")}
# ---- per issue time: counts (raw, alt), cell counts, n_inbound
T_info = {}
for T, g in rows.groupby("T"):
    off = g["offset_min"].to_numpy()
    T_info[pd.Timestamp(T)] = {"raw": sd.bin_counts(off), "alt": sd.bin_counts(off[g["keep_alt"].to_numpy()]), "cc": sd.cell_counts(off, g["dist_to_apt_nm"].to_numpy(), g["alt_ft"].to_numpy()), "n": len(g)}
Z = {"raw": np.zeros(sd.H), "alt": np.zeros(sd.H), "cc": np.zeros((sd.H, len(sd.CELLS))), "n": 0}
def day_rows(d, exclude):
    """Feature rows for every issue slot of day d; climatology and landing rates exclude the days in `exclude`."""
    use = [x for x in days if x not in exclude]; prof = sd.profile(frames, use); rates = sd.land_rates(per_day, exclude=exclude); pv = np.array([rates[c] for c in sd.CELLS])
    dow, base = frames[d][0], dt.datetime.combine(d, dt.time(0, 0)); out, tgt, meta = [], [], []
    for s in range(0, 96 - sd.H + 1):
        info = T_info.get(pd.Timestamp(base + dt.timedelta(minutes=15 * s)), Z); clim = sd.clim_bins(prof, dow, s)
        counts = {"raw": info["raw"], "alt": info["alt"], "prob": info["cc"] @ pv}
        for b in range(sd.H):
            out.append(sd.feature_row(s, b, clim, counts, info["n"])); tgt.append(actual[d][s + b]); meta.append((d, s, b))
    return pd.DataFrame(out), np.array(tgt), meta
res = []; cache_train = {}
for i, d in enumerate(days):
    Xtr, ytr = [], []
    for d2 in days:
        if d2 == d: continue
        X2, y2, _ = day_rows(d2, {d, d2}); Xtr.append(X2); ytr.append(y2)
    Xtr, ytr = pd.concat(Xtr, ignore_index=True), np.concatenate(ytr)
    Xte, yte, meta = day_rows(d, {d})
    s1, s2 = sd.RidgeStack().fit(Xtr, ytr), sd.LgbStack().fit(Xtr, ytr)
    r = pd.DataFrame(meta, columns=["day", "s", "b"]); r["actual"] = yte; r["clim"] = Xte["clim"].to_numpy(); r["feed_alt"] = Xte["feed_alt"].to_numpy()
    r["S1"] = s1.predict(Xte); r["S2"] = s2.predict(Xte); res.append(r)
    if i % 8 == 0: print("fold", i + 1, "of", len(days), flush=True)
R = pd.concat(res, ignore_index=True); R.to_pickle("stacked_preds.pkl")
UNSEEN = {dt.date(2026, 10, 1), dt.date(2026, 11, 1), dt.date(2026, 12, 1)}
def acc_table(sub, label):
    rows_ = []
    for name in ("clim", "feed_alt", "S1", "S2"):
        e = sub[name] - sub["actual"]
        rows_.append({"set": label, "forecast": name, **{f"mae_b{b}": round(float(e[sub.b == b].abs().mean()), 3) for b in range(4)}, **{f"bias_b{b}": round(float(e[sub.b == b].mean()), 2) for b in range(4)}})
    return pd.DataFrame(rows_)
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 30)
print("\n== count accuracy (arrivals per quarter-hour)"); print(acc_table(R, "38 days").to_string(index=False)); print(acc_table(R[R.day.isin(UNSEEN)], "3 unseen days").to_string(index=False))
print("\n== per-day wins (S2 day MAE below clim day MAE), bins 0 and 1 and all bins")
for lab, sel in (("bin0", R.b == 0), ("bin1", R.b == 1), ("all", R.b >= 0)):
    g = R[sel].groupby("day").apply(lambda x: ((x["S2"] - x["actual"]).abs().mean(), (x["clim"] - x["actual"]).abs().mean()), include_groups=False)
    print(lab, "S2 beats clim on", sum(1 for a, c in g if a < c), "of", len(g), "days")
# ---- the warning rule
def lead(note, act, cap):
    later = [b for b in note.window_bins if b > note.at and act.get(b, 0) > cap]
    return (min(later) - note.at).total_seconds() / 60 if later else None
def replay_day(name, d, aar):
    sub = R[(R.day == d) & (R.b == 0)].sort_values("s"); base = dt.datetime.combine(d, dt.time(0, 0))
    allb = R[R.day == d].pivot(index="s", columns="b", values=name)
    runs = [sd.to_run(base + dt.timedelta(minutes=15 * s), list(allb.loc[s])) for s in allb.index]
    act = {base + dt.timedelta(minutes=15 * k): float(v) for k, v in enumerate(actual[d])}
    out = wr.replay(runs, act, aar, days=1); cap = wr.capacity_per_bin(aar); j_ = out["judged"]
    return {"day": d, "true": j_["true"], "false": j_["false"], "overloads": j_["n_overloads"], "caught": j_["caught"], "notes": j_["n_notifications"], "leads": [x for x in (lead(n, act, cap) for n in out["notifications"]) if x is not None]}
AARS = [60, 80, 90, 100, 110, 120, 130]; per = {}
for name in ("clim", "feed_alt", "S1", "S2"):
    for aar in AARS: per[(name, aar)] = [replay_day(name, d, aar) for d in days]
def summ(rr):
    T, F, O, C, N = (sum(r[k] for r in rr) for k in ("true", "false", "overloads", "caught", "notes")); L = [x for r in rr for x in r["leads"]]
    return {"days": len(rr), "over_bins": O, "notes": N, "precision": T / (T + F) if T + F else None, "recall": C / O if O else None, "fa_per_day": F / len(rr), "lead": float(np.median(L)) if L else None}
rng = np.random.default_rng(0)
def wtable(subset, label):
    out = []
    for (name, aar), rr0 in per.items():
        rr = [r for r in rr0 if r["day"] in subset]; s = summ(rr); pb, rb = [], []
        for _ in range(1500):
            q = summ([rr[k] for k in rng.integers(0, len(rr), len(rr))])
            if q["precision"] is not None: pb.append(q["precision"])
            if q["recall"] is not None: rb.append(q["recall"])
        ci = lambda x: f"{np.percentile(x,2.5):.2f}-{np.percentile(x,97.5):.2f}" if len(x) > 50 else ""
        out.append({"set": label, "forecast": name, "aar": aar, **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()}, "prec_ci": ci(pb), "rec_ci": ci(rb)})
    return pd.DataFrame(out)
W = pd.concat([wtable(set(days), "38 days"), wtable(UNSEEN, "3 unseen")]); W.to_pickle("stacked_warning.pkl")
for lab in ("38 days", "3 unseen"):
    print(f"\n== warning, {lab}"); print(W[W.set == lab].drop(columns="set").to_string(index=False))
# ---- bars (as written in the plan, primary S2)
e = R["S2"] - R["actual"]; ec = R["clim"] - R["actual"]
b1a = all(e[R.b == b].abs().mean() <= 0.9 * ec[R.b == b].abs().mean() for b in range(4))
def wins(b):
    g = R[R.b == b].groupby("day").apply(lambda x: ((x["S2"] - x["actual"]).abs().mean() < (x["clim"] - x["actual"]).abs().mean()), include_groups=False); return int(g.sum())
b1b = wins(0) >= 24 and wins(1) >= 24
b2 = all(abs(e[R.b == b].mean()) <= 0.5 for b in range(4))
w90 = W[(W.set == "38 days") & (W.forecast == "S2") & (W.aar == 90)].iloc[0]
b3 = (w90["precision"] is not None and not pd.isna(w90["precision"]) and w90["precision"] >= 0.5 and w90["recall"] >= 0.25 and w90["fa_per_day"] <= 1.0)
print("\n== BARS (S2, 38 nested-LODO days)")
print("B1 accuracy: MAE >=10% lower than climatology on every bin:", b1a, "| per-bin reduction:", [round(100 * (1 - e[R.b == b].abs().mean() / ec[R.b == b].abs().mean()), 1) for b in range(4)], "| days won bin0, bin1:", wins(0), wins(1), "(need 24 of 38)  ->", b1a and b1b)
print("B2 calibration: |bias| <= 0.5 in every bin:", b2, [round(float(e[R.b == b].mean()), 2) for b in range(4)])
print("B3 warning at AAR 90: precision >= 0.5, recall >= 0.25, false alarms <= 1.0/day:", b3, "| precision", w90["precision"], "recall", w90["recall"], "fa/day", w90["fa_per_day"], "notifications", w90["notes"])
print("ALL BARS MET:", bool(b1a and b1b and b2 and b3))
