import math, sys, joblib, numpy as np, pandas as pd
sys.path.insert(0,"/tmp/claude-0/s/722620031703/scratchpad/wt_dp2/src")
HEAVY={"B762","B763","B764","B772","B773","B77L","B77W","B778","B779","B788","B789","B78X","B742","B744","B748","A332","A333","A338","A339","A342","A343","A345","A346","A359","A35K","A388","MD11","IL76","A124","C17","C5M"}
PHASES=["ground","climb","descent","cruise","level","unknown"]
FEATS=["dist_to_apt_nm","heading_err_deg","bearing_sin","bearing_cos","alt_ft","gs_kt","vrate_fpm","closure_kt","closure_geom_kt","turn_rate_dps","sel_altitude_ft",
       "airport_inbound_count","hour_sin","hour_cos","dow_sin","dow_cos","is_heavy","phase"]
def features(df):
    d=df.copy(); two=2*math.pi
    d["is_heavy"]=d["ac_type"].isin(HEAVY).astype(int)
    d["hour_sin"]=np.sin(d["hour_utc"]/24*two); d["hour_cos"]=np.cos(d["hour_utc"]/24*two)
    d["dow_sin"]=np.sin((d["dow"]-1)/7*two); d["dow_cos"]=np.cos((d["dow"]-1)/7*two)
    d["bearing_sin"]=np.sin(np.radians(d["bearing_to_apt"])); d["bearing_cos"]=np.cos(np.radians(d["bearing_to_apt"]))
    d["closure_geom_kt"]=d["gs_kt"]*np.cos(np.radians(d["heading_err_deg"]))
    for c in FEATS:
        if c!="phase": d[c]=d[c].astype("float64")
    d["phase"]=pd.Categorical(d["phase"].fillna("unknown"),categories=PHASES)
    return d
if __name__=="__main__":
    df=pd.read_pickle(sys.argv[1]); X=features(df)
    m=joblib.load("champ.joblib")
    df["pred"]=m.predict(X[FEATS]).clip(min=0); df["err"]=df["pred"]-df["minutes_to_touchdown"]
    df.to_pickle(sys.argv[2]); HALF=2.276538246154634
    df["cov"]=df["err"].abs()<=HALF
    print("pooled coverage %.4f on n=%d"%(df["cov"].mean(),len(df)))
    print(df.groupby("obs_date").agg(n=("cov","size"),coverage=("cov","mean"),mae=("err",lambda e:e.abs().mean())).round(4))
