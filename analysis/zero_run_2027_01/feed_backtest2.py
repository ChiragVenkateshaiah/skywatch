"""Backtest of a warning fed by Model 1's predicted landings (docs/GATE_C_BACKTEST_2027-01.md follow-up). Read-only data; no job run.
At each issue time T (every 15 min) use the inbound aircraft as of T (latest report within 60 s, same filters as score_eta), score them with the exported v9 champion,
count predicted touchdowns in the next 4 quarter-hours, run the frozen rule, judge against actual counts. Baseline: the weekday/slot climatology, leave-one-day-out."""
import datetime as dt, json, math, os, subprocess, sys, types
import numpy as np, pandas as pd, joblib
sys.path.insert(0, "/tmp/claude-0/s/722620031703/scratchpad/wt_gb/src"); sys.path.insert(0, ".")
from lib import warning_rule as wr
import score_local as sl
src = open("/tmp/claude-0/s/722620031703/scratchpad/wt_trial/src/demand_lib.py").read().replace("# COMMAND ----------", "")
m = types.ModuleType("demand_lib"); exec(compile(src, "demand_lib.py", "exec"), m.__dict__)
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
# ---- actual counts per bin (same source as the climatology backtest)
demand = query("SELECT d.bin_date, d.bin_start_ts, d.arrivals, d.hour_utc, d.dow FROM skywatch.stream.gold_demand_15m d JOIN skywatch.stream.gold_day_quality q ON q.day = d.bin_date WHERE q.usable AND d.apt_icao = 'KATL'")
demand["arrivals"] = demand["arrivals"].astype(float); demand["hour_utc"] = demand["hour_utc"].astype(int); demand["dow"] = demand["dow"].astype(int)
demand["bin_date"] = pd.to_datetime(demand["bin_date"]).dt.date; demand["bin_start_ts"] = pd.to_datetime(demand["bin_start_ts"]).dt.tz_localize(None)
frames = m.to_day_frames(demand); days = sorted(frames); H = 4
print("days:", len(days))
# ---- feed rows (cached)
if os.path.exists("feed_rows.pkl"): rows = pd.read_pickle("feed_rows.pkl")
else:
    rows = query(open("feed_query.sql").read())
    for c in rows.columns:
        if c not in ("T", "icao", "ac_type", "snapshot_ts", "phase"): rows[c] = pd.to_numeric(rows[c])
    rows["T"] = pd.to_datetime(rows["T"]).dt.tz_localize(None); rows["snapshot_ts"] = pd.to_datetime(rows["snapshot_ts"]).dt.tz_localize(None)
    rows.to_pickle("feed_rows.pkl")
print("feed rows:", len(rows), "issue times:", rows["T"].nunique())
rows["hour_utc"] = rows["snapshot_ts"].dt.hour; rows["dow"] = (rows["snapshot_ts"].dt.weekday + 1) % 7 + 1
model = joblib.load("champ.joblib")
rows["eta"] = model.predict(sl.features(rows)[sl.FEATS]).clip(min=0)
rows["pred_td"] = rows["snapshot_ts"] + pd.to_timedelta(rows["eta"], unit="m")
rows["alt_filter_keep"] = ~((rows["dist_to_apt_nm"] <= 25) & (rows["alt_ft"] >= 12000))
rows["offset_min"] = (rows["pred_td"] - rows["T"]).dt.total_seconds() / 60.0
def feed_counts(sub):   # array [n_T, 4] predicted landings in [T+15b, T+15(b+1))
    out = {}
    for T, g in sub.groupby("T"):
        off = g["offset_min"].to_numpy(); out[T] = np.array([int(((off >= 15 * b) & (off < 15 * (b + 1))).sum()) for b in range(H)], float)
    return out
cnt_raw, cnt_alt = feed_counts(rows), feed_counts(rows[rows["alt_filter_keep"]])

# ---- landing probability (defined AFTER the first result showed raw counts are dominated by aircraft that never land): leave-one-day-out, distance x altitude bands
tds = query("SELECT icao, touchdown_ts FROM skywatch.stream.gold_touchdowns WHERE apt_icao = 'KATL' AND date(touchdown_ts) IN (SELECT day FROM skywatch.stream.gold_day_quality WHERE usable)")
tds["touchdown_ts"] = pd.to_datetime(tds["touchdown_ts"]).dt.tz_localize(None)
j = rows[["T", "icao"]].reset_index().merge(tds, on="icao", how="left")
j = j[(j["touchdown_ts"] >= j["T"] - pd.Timedelta(seconds=60)) & (j["touchdown_ts"] <= j["T"] + pd.Timedelta(minutes=90))]
rows["landed"] = False; rows.loc[j["index"].unique(), "landed"] = True
rows["day"] = rows["T"].dt.date
rows["dband"] = pd.cut(rows["dist_to_apt_nm"], [-1, 25, 60, 121], labels=["d0", "d1", "d2"]).astype(str)
rows["aband"] = pd.cut(rows["alt_ft"], [-1e9, 3000, 6000, 12000, 1e9], labels=["a0", "a1", "a2", "a3"]).astype(str)
rows["cell"] = rows["dband"] + rows["aband"]
tot = rows.groupby(["day", "cell"])["landed"].agg(["sum", "size"]).reset_index()
allc = rows.groupby("cell")["landed"].agg(["sum", "size"])
def p_lodo(day):
    t = tot[tot["day"] == day].set_index("cell")
    sums = allc["sum"].sub(t["sum"], fill_value=0); sizes = allc["size"].sub(t["size"], fill_value=0)
    return (sums / sizes.where(sizes > 0)).to_dict()
pday = {d: p_lodo(d) for d in days}
rows["p_land"] = [pday[d].get(c, np.nan) for d, c in zip(rows["day"], rows["cell"])]
rows["p_land"] = rows["p_land"].fillna(rows["landed"].mean())
print("landing probability cells (all days): ", {c: round(float(r["sum"]) / float(r["size"]), 3) for c, r in allc.iterrows()})
def feed_counts_w(sub):
    out = {}
    for T, g in sub.groupby("T"):
        off = g["offset_min"].to_numpy(); w = g["p_land"].to_numpy()
        out[T] = np.array([float(w[(off >= 15 * b) & (off < 15 * (b + 1))].sum()) for b in range(H)])
    return out
cnt_prob = feed_counts_w(rows)
# ---- climatology baseline (leave-one-day-out) and actuals
def profile(use):
    p = {}
    for d in use:
        fr, dw = frames[d], int(frames[d]["dow"].iloc[0])
        for s, a in zip(fr["slot"], fr["arrivals"]): p.setdefault((dw, s), []).append(float(a)); p.setdefault(("*", s), []).append(float(a))
    return {k: float(np.nanmean(v)) for k, v in p.items() if not np.all(np.isnan(v))}
Z90 = 1.2815515655446004
def runs_for(d, variant):
    fr = frames[d]; dw = int(fr["dow"].iloc[0]); base = dt.datetime.combine(d, dt.time(0, 0))
    actual = {base + dt.timedelta(minutes=15 * s): (0.0 if np.isnan(a) else float(a)) for s, a in zip(fr["slot"], fr["arrivals"])}
    prof = profile([x for x in days if x != d]); runs = []; acc = []
    for s in range(0, 96 - H + 1):
        T = base + dt.timedelta(minutes=15 * s)
        clim = [prof.get((dw, s + i), prof.get(("*", s + i), 0.0)) for i in range(H)]
        feed = list(cnt_raw.get(pd.Timestamp(T), np.zeros(H))); feed_a = list(cnt_alt.get(pd.Timestamp(T), np.zeros(H)))
        fp = list(cnt_prob.get(pd.Timestamp(T), np.zeros(H)))
        mus = {"climatology": clim, "feed": feed, "feed_altfilter": feed_a, "hybrid_max": [max(a, b) for a, b in zip(feed_a, clim)],
               "feed_prob": fp, "hybrid_prob": [fp[0], fp[1], clim[2], clim[3]]}[variant]
        runs.append({"scored_at": T, "bins": [{"bin_start": base + dt.timedelta(minutes=15 * (s + i)), "mean": mu, "q90": mu + Z90 * math.sqrt(max(mu, 1.0))} for i, mu in enumerate(mus)]})
        for i in range(H): acc.append((i, mus[i], actual.get(base + dt.timedelta(minutes=15 * (s + i)), 0.0)))
    return runs, actual, acc
def lead(note, actual, cap):
    later = [b for b in note.window_bins if b > note.at and actual.get(b, 0) > cap]
    return (min(later) - note.at).total_seconds() / 60 if later else None
VARIANTS = ["climatology", "feed", "feed_altfilter", "hybrid_max", "feed_prob", "hybrid_prob"]; AARS = [60, 80, 90, 100, 110, 120, 130]
UNSEEN = {dt.date(2026, 10, 1), dt.date(2026, 11, 1), dt.date(2026, 12, 1)}
per, accs = {}, {v: [] for v in VARIANTS}
for v in VARIANTS:
    cache = {d: runs_for(d, v) for d in days}
    for d in days: accs[v] += [(d, *a) for a in cache[d][2]]
    for aar in AARS:
        recs = []; cap = wr.capacity_per_bin(aar)
        for d in days:
            runs, actual, _ = cache[d]; out = wr.replay(runs, actual, aar, days=1); j = out["judged"]
            recs.append({"day": d, "true": j["true"], "false": j["false"], "overloads": j["n_overloads"], "caught": j["caught"], "notes": j["n_notifications"], "leads": [x for x in (lead(n, actual, cap) for n in out["notifications"]) if x is not None]})
        per[(v, aar)] = recs
def summ(recs):
    T, F, O, C, N = (sum(r[k] for r in recs) for k in ("true", "false", "overloads", "caught", "notes")); L = [x for r in recs for x in r["leads"]]
    return {"n_days": len(recs), "overload_bins": O, "notifications": N, "precision": T / (T + F) if T + F else None, "recall": C / O if O else None, "false_per_day": F / len(recs), "median_lead": float(np.median(L)) if L else None}
rng = np.random.default_rng(0)
def table(subset_days, label):
    out = []
    for (v, aar), recs in per.items():
        rr = [r for r in recs if r["day"] in subset_days]; s = summ(rr); pb, rb = [], []
        for _ in range(1500):
            q = summ([rr[i] for i in rng.integers(0, len(rr), len(rr))])
            if q["precision"] is not None: pb.append(q["precision"])
            if q["recall"] is not None: rb.append(q["recall"])
        ci = lambda x: f"{np.percentile(x,2.5):.2f}-{np.percentile(x,97.5):.2f}" if len(x) > 50 else ""
        out.append({"set": label, "variant": v, "aar": aar, **{k: (round(x, 3) if isinstance(x, float) else x) for k, x in s.items()}, "prec_ci": ci(pb), "rec_ci": ci(rb)})
    return pd.DataFrame(out)
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 30)
allt = table(set(days), "all 38 days"); unseen = table(UNSEEN, "3 days v9 never trained on")
res = pd.concat([allt, unseen]); res.to_pickle("feed_results.pkl")
for lab, df in (("ALL 38 DAYS (Model 1 in-sample on 35 of them)", allt), ("3 UNSEEN DAYS (out-of-sample for Model 1)", unseen)):
    print("\n==", lab); print(df[["variant", "aar", "overload_bins", "notifications", "precision", "prec_ci", "recall", "rec_ci", "false_per_day", "median_lead"]].to_string(index=False))
print("\n== per-bin count accuracy (mean abs error and bias, arrivals per bin) by horizon bin, all 38 days / 3 unseen days")
for v in VARIANTS:
    a = pd.DataFrame(accs[v], columns=["day", "h", "pred", "actual"]); a["err"] = a["pred"] - a["actual"]
    for lab, sub in (("all", a), ("unseen", a[a["day"].isin(UNSEEN)])):
        g = sub.groupby("h").agg(mae=("err", lambda e: e.abs().mean()), bias=("err", "mean"), n=("err", "size")).round(2)
        print(f"{v:15s} {lab:7s} MAE by bin0..3: {list(g['mae'])} | bias: {list(g['bias'])} | n/bin {int(g['n'].iloc[0])}")
