import numpy as np, pandas as pd
df=pd.read_pickle("scored_check.pkl"); HALF=2.276538246154634
df["abs"]=df["err"].abs()
bins=[0,5,10,15,25,41]; labels=["0-5","5-10","10-15","15-25","25-40"]
df["bucket"]=pd.cut(df["pred"],bins=bins,labels=labels,right=False)
print("== coverage of the stored constant width (%.3f) by predicted minutes to touchdown, pooled and by day =="%HALF)
g=df.assign(cov=df["abs"]<=HALF).groupby(["bucket","obs_date"],observed=True)["cov"].agg(["mean","size"]).unstack("obs_date")
pooled=df.assign(cov=df["abs"]<=HALF).groupby("bucket",observed=True)["cov"].agg(["mean","size"])
out=pd.DataFrame({"n":pooled["size"],"pooled":pooled["mean"].round(3)})
for d in sorted(df["obs_date"].unique()): out[d]=g[("mean",d)].round(3)
print(out.to_string())
print("\n== q80 of |error| (the width that would give 80 %) by bucket and day ==")
q=df.groupby(["bucket","obs_date"],observed=True)["abs"].quantile(0.8).unstack("obs_date").round(2); q["pooled"]=df.groupby("bucket",observed=True)["abs"].quantile(0.8).round(2); print(q.to_string())
print("\n== q80 of |error| per day (all buckets) =="); print(df.groupby("obs_date")["abs"].quantile(0.8).round(3).to_dict(), "| stored width", round(HALF,3))
# leave-one-day-out: fit width on the other two days, evaluate on the held-out day
def interval_score(e,half,alpha=0.2):
    miss=np.maximum(np.abs(e)-half,0); return 2*half+(2/alpha)*miss
days=sorted(df["obs_date"].unique()); rows=[]
for d in days:
    tr,te=df[df["obs_date"]!=d],df[df["obs_date"]==d].copy()
    hc=tr["abs"].quantile(0.8); hb=tr.groupby("bucket",observed=True)["abs"].quantile(0.8)
    te["h_const"]=hc; te["h_bucket"]=te["bucket"].map(hb).astype(float)
    for name,col in (("constant","h_const"),("bucketed","h_bucket")):
        cov=(te["abs"]<=te[col]); rows.append({"held_out":d,"method":name,"coverage":cov.mean(),"mean_width":2*te[col].mean(),"interval_score":interval_score(te["err"],te[col]).mean(),
            **{f"cov_{b}":cov[te["bucket"]==b].mean() for b in labels}})
r=pd.DataFrame(rows); print("\n== leave-one-day-out (width fitted on the other two days; 80 % target) =="); print(r.round(3).to_string(index=False))
print("\nmean over held-out days:"); print(r.groupby("method")[["coverage","mean_width","interval_score"]].mean().round(3).to_string())
print("\nspread of per-day coverage at the stored width: min %.3f max %.3f (range %.1f points)"%(df.groupby("obs_date").apply(lambda x:(x['abs']<=HALF).mean()).min(),df.groupby("obs_date").apply(lambda x:(x['abs']<=HALF).mean()).max(),100*(df.groupby("obs_date").apply(lambda x:(x['abs']<=HALF).mean()).max()-df.groupby("obs_date").apply(lambda x:(x['abs']<=HALF).mean()).min())))
# effective number of independent units: landings (seg_id) and days
print("\nrows %d, distinct landings (seg_id) %d, days %d"%(len(df),df["seg_id"].nunique(),df["obs_date"].nunique()))
# landing-level coverage (one prediction per landing: the one closest to 20 min before touchdown)
pick=df.assign(gap=(df["minutes_to_touchdown"]-20).abs()).sort_values(["seg_id","gap"]).drop_duplicates("seg_id")
print("one prediction per landing (closest to 20 min before touchdown): n=%d coverage %.3f"%(len(pick),(pick["abs"]<=HALF).mean()), pick.groupby("obs_date").apply(lambda x: round((x['abs']<=HALF).mean(),3)).to_dict())
