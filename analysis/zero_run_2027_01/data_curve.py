"""How much does the weekday/slot climatology improve with more days, and what is the count-noise floor? (read-only data; zero runs)"""
import sys, types, json, subprocess, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, "/tmp/claude-0/s/722620031703/scratchpad/wt_st/src")
from lib import stacked_demand as sd
srcd = open("/tmp/claude-0/s/722620031703/scratchpad/wt_trial/src/demand_lib.py").read().replace("# COMMAND ----------", "")
m = types.ModuleType("demand_lib"); exec(compile(srcd, "demand_lib.py", "exec"), m.__dict__)
WH = open("/tmp/claude-0/s/722620031703/scratchpad/eval/wh.txt").read().strip()
r = json.loads(subprocess.run(["/opt/dbcli/databricks","api","post","/api/2.0/sql/statements","--json",json.dumps({"warehouse_id":WH,"statement":"SELECT d.bin_date, d.bin_start_ts, d.arrivals, d.hour_utc, d.dow FROM skywatch.stream.gold_demand_15m d JOIN skywatch.stream.gold_day_quality q ON q.day = d.bin_date WHERE q.usable AND d.apt_icao = 'KATL'","wait_timeout":"50s"})],capture_output=True,text=True).stdout)
cols=[c["name"] for c in r["manifest"]["schema"]["columns"]]; demand=pd.DataFrame(r["result"]["data_array"],columns=cols)
demand["arrivals"]=demand["arrivals"].astype(float); demand["hour_utc"]=demand["hour_utc"].astype(int); demand["dow"]=demand["dow"].astype(int)
demand["bin_date"]=pd.to_datetime(demand["bin_date"]).dt.date; demand["bin_start_ts"]=pd.to_datetime(demand["bin_start_ts"]).dt.tz_localize(None)
dfr=m.to_day_frames(demand); days=sorted(dfr); frames={d:(int(dfr[d]["dow"].iloc[0]), dfr[d]["arrivals"].to_numpy(float)) for d in days}
act={d:np.nan_to_num(frames[d][1],nan=0.0) for d in days}
print("days:",len(days),"| per weekday (Spark dow 1=Sun):",pd.Series([frames[d][0] for d in days]).value_counts().sort_index().to_dict())
rng=np.random.default_rng(0)
def mae_for(k, reps):
    errs=[]
    for d in days:
        others=[x for x in days if x!=d]
        for _ in range(reps):
            use=list(rng.choice(others, size=min(k,len(others)), replace=False)); prof=sd.profile(frames,use); dow=frames[d][0]
            pred=np.array([sd.clim_bins(prof,dow,s,1)[0] for s in range(96)])
            errs.append(np.abs(pred-act[d]).mean())
    return float(np.mean(errs)), float(np.std(errs)/np.sqrt(len(errs)))
print("\n== climatology (weekday/slot, all-weekday fallback) mean absolute error per quarter-hour by number of training days (leave-one-day-out, random subsets)")
for k in (5,10,15,20,25,30,37):
    mae,se=mae_for(k, 4 if k<37 else 1); print(f"  k={k:2d} days: MAE {mae:.3f}  (+/- {se:.3f})")
# all-weekday profile only (ignores weekday) for comparison
def mae_star(k):
    errs=[]
    for d in days:
        others=[x for x in days if x!=d]; use=list(rng.choice(others,size=min(k,len(others)),replace=False)); prof=sd.profile(frames,use)
        pred=np.array([prof.get(("*",s),0.0) for s in range(96)]); errs.append(np.abs(pred-act[d]).mean())
    return float(np.mean(errs))
print("  all-weekday-only profile, 37 days: MAE %.3f"%mae_star(37))
# Poisson noise floor: if the true mean were the in-sample (weekday,slot) mean (optimistic), the best achievable MAE of a count forecast
prof_all=sd.profile(frames,days)
from scipy.stats import poisson
floors=[]; disp=[]
for d in days:
    for s in range(96):
        mu=prof_all.get((frames[d][0],s), prof_all.get(("*",s),0.0))
        if mu>0:
            k=np.arange(0,int(mu*4+30)); p=poisson.pmf(k,mu); floors.append((p*np.abs(k-mu)).sum())
print("\nPoisson noise floor (if each bin were Poisson around the in-sample weekday/slot mean): MAE %.3f per quarter-hour"%np.mean(floors))
# overdispersion: variance/mean within (weekday, slot) cells with >=4 days
cells={}
for d in days:
    for s in range(96):
        if not np.isnan(frames[d][1][s]): cells.setdefault((frames[d][0],s),[]).append(frames[d][1][s])
ratios=[np.var(v,ddof=1)/np.mean(v) for v in cells.values() if len(v)>=4 and np.mean(v)>=5]
print("variance/mean within (weekday,slot) cells (>=4 days, mean>=5): median %.2f (1.0 = Poisson), n cells %d"%(np.median(ratios),len(ratios)))

# ---- pooled (all-weekday) profile learning curve and the exact per-bin baselines used elsewhere
print("\n== pooled all-weekday profile: MAE by number of training days")
for k in (5, 10, 15, 20, 25, 30, 37):
    errs = []
    for d in days:
        others = [x for x in days if x != d]
        for _ in range(4 if k < 37 else 1):
            use = list(rng.choice(others, size=min(k, len(others)), replace=False)); prof = sd.profile(frames, use)
            errs.append(np.abs(np.array([prof.get(("*", s), 0.0) for s in range(96)]) - act[d]).mean())
    print(f"  k={k:2d}: MAE {np.mean(errs):.3f}")
R = pd.read_pickle("stacked_preds.pkl")
pooled = []
for d in days:
    prof = sd.profile(frames, [x for x in days if x != d])
    for s in range(0, 93):
        for b in range(4): pooled.append((d, s, b, prof.get(("*", s + b), 0.0)))
P = pd.DataFrame(pooled, columns=["day", "s", "b", "pooled"]); R = R.merge(P, on=["day", "s", "b"])
print("\n== MAE per bin: served-style weekday/slot climatology vs pooled vs stacked S2")
for b in range(4):
    x = R[R.b == b]
    print(f"bin {b}: clim(dow) {np.abs(x.clim-x.actual).mean():.3f} | pooled {np.abs(x.pooled-x.actual).mean():.3f} | S2 {np.abs(x.S2-x.actual).mean():.3f} | S2 vs pooled {100*(1-np.abs(x.S2-x.actual).mean()/np.abs(x.pooled-x.actual).mean()):.1f} %")
R.to_pickle("stacked_preds_with_pooled.pkl")
