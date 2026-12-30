"""Run a benchmark file against the Genie space via the conversation API (run from the repo root:
   python sql/genie/run_benchmarks.py [path]; the path defaults to sql/genie/benchmarks.json, v1. For v2 pass
   sql/genie/benchmarks_v2.json. A file with an `approval` block is refused unless `approval.approved` is true.
   Running it asks Genie real questions: it needs a go-ahead, and the workspace must allow runs). Auto items: compares Genie result values with the reference SQL;
   manual items print the answer for a person to read. Known limit: if the reference query returns no rows
   (seen once, B04 in run 3), re-run that reference by hand before scoring."""
import json, subprocess, sys, time
SP="01f1a7adfd07143d8c92fd72fa8fa48f"; WH="8fd481cbf45ac93e"
def api(m, path, body=None):
    c=["databricks","api",m,path,"--profile","skywatch"]+(["--json",json.dumps(body)] if body else [])
    r=subprocess.run(c,capture_output=True,text=True); s=r.stdout+r.stderr
    try: return json.loads(s[s.index("{"):])
    except Exception: return {"_raw":s[:300]}
def rows(sql):
    d=api("post","/api/2.0/sql/statements",{"warehouse_id":WH,"wait_timeout":"50s","statement":sql})
    return d.get("result",{}).get("data_array",[]) or []
def norm(v):
    try: return round(float(v),1)
    except Exception: return str(v).strip().lower()
PATH=sys.argv[1] if len(sys.argv)>1 else "sql/genie/benchmarks.json"
DOC=json.load(open(PATH))
if "approval" in DOC and DOC["approval"].get("approved") is not True:
    sys.exit(f"{PATH}: pass bar not approved; refusing to run")
B=DOC["benchmarks"]
out=[]
for b in B:
    d=api("post",f"/api/2.0/genie/spaces/{SP}/start-conversation",{"content":b["question"]})
    if "conversation_id" not in d: print(b["id"],"START FAIL",d); out.append((b["id"],"ERR")); continue
    cid,mid=d["conversation_id"],d["message_id"]
    for _ in range(45):
        m=api("get",f"/api/2.0/genie/spaces/{SP}/conversations/{cid}/messages/{mid}")
        if m.get("status") in ("COMPLETED","FAILED","CANCELLED"): break
        time.sleep(4)
    text=""; sql=""; aid=None
    for a in m.get("attachments",[]):
        if "text" in a: text+=a["text"].get("content","")+" "
        if "query" in a: sql=a["query"].get("query",""); aid=a["attachment_id"]
    res=[]
    if aid:
        qr=api("get",f"/api/2.0/genie/spaces/{SP}/conversations/{cid}/messages/{mid}/attachments/{aid}/query-result")
        res=qr.get("statement_response",{}).get("result",{}).get("data_array",[]) or []
    verdict="MANUAL"
    if b["kind"]=="auto":
        ref=rows(b["reference_sql"])
        rc=[norm(c) for r in ref for c in r]; gc=[norm(c) for r in res for c in r]
        ok = len(ref)==len(res) and all(x in gc for x in rc) and len(ref)>0
        verdict="PASS" if ok else "FAIL"
        print(b["id"],verdict,"| ref:",ref[:3],"| genie:",res[:3],"| sql:",sql[:120].replace("\n"," "))
    else:
        print(b["id"],"MANUAL | text:",text[:600],"| sql:",sql[:150].replace("\n"," "),"| res:",res[:2])
    out.append((b["id"],verdict))
print(out)
