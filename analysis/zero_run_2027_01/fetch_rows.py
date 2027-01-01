import json, subprocess, sys, pandas as pd
WH=open('/tmp/claude-0/s/722620031703/scratchpad/eval/wh.txt').read().strip()
def api(method, path, body=None):
    cmd=["/opt/dbcli/databricks","api",method,path]
    if body is not None: cmd+=["--json",json.dumps(body)]
    return json.loads(subprocess.run(cmd,capture_output=True,text=True).stdout)
def query(sql):
    r=api("post","/api/2.0/sql/statements",{"warehouse_id":WH,"statement":sql,"wait_timeout":"50s","disposition":"INLINE","format":"JSON_ARRAY"})
    assert r["status"]["state"]=="SUCCEEDED", r["status"]
    cols=[c["name"] for c in r["manifest"]["schema"]["columns"]]; rows=list(r["result"]["data_array"])
    nxt=r["result"].get("next_chunk_index"); sid=r["statement_id"]
    while nxt is not None:
        c=api("get",f"/api/2.0/sql/statements/{sid}/result/chunks/{nxt}"); rows+=c["data_array"]; nxt=c.get("next_chunk_index")
    return pd.DataFrame(rows,columns=cols)
days=sys.argv[1].split(",")
SQL=f"""SELECT a.seg_id, a.icao, a.ac_type, a.snapshot_ts, date_format(a.snapshot_ts,'yyyy-MM-dd') obs_date, a.touchdown_ts, a.minutes_to_touchdown,
 a.dist_to_apt_nm, a.bearing_to_apt, a.heading_err_deg, a.alt_ft, a.gs_kt, a.vrate_fpm, a.closure_kt, a.turn_rate_dps, a.sel_altitude_ft,
 a.airport_inbound_count, a.phase, a.hour_utc, a.dow
FROM skywatch.stream.gold_arrival_tracks a JOIN (SELECT seg_id FROM skywatch.stream.gold_touchdowns WHERE touchdown_confidence='confirmed') c USING (seg_id)
WHERE a.minutes_to_touchdown BETWEEN 0.5 AND 40 AND a.dist_to_apt_nm IS NOT NULL AND a.alt_ft IS NOT NULL AND a.gs_kt > 60
  AND date_format(a.snapshot_ts,'yyyy-MM-dd') IN ({",".join("'"+d+"'" for d in days)})"""
df=query(SQL)
for c in df.columns:
    if c not in ("seg_id","icao","ac_type","obs_date","phase","snapshot_ts","touchdown_ts"): df[c]=pd.to_numeric(df[c])
df["snapshot_ts"]=pd.to_datetime(df["snapshot_ts"]).dt.tz_localize(None); df["touchdown_ts"]=pd.to_datetime(df["touchdown_ts"]).dt.tz_localize(None)
df.to_pickle(sys.argv[2]); print(len(df), df.groupby("obs_date").size().to_dict())
