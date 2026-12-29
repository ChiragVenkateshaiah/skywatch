# Databricks notebook source
# MAGIC %md
# MAGIC # M3 replay report: would the warning rule have been right? (docs/M3_WARNING_PLAN.md, step 3)
# MAGIC
# MAGIC Reads `<stream>.demand_forecast` (Model 2 runs) and `<stream>.gold_touchdowns` (confirmed landings), builds the
# MAGIC `runs` / `actual_by_bin` inputs with `lib.warning_inputs`, runs `lib.warning_rule.replay` for the AAR you give and
# MAGIC prints the judged result (true / false / unjudged messages, caught / missed overloads, precision, recall).
# MAGIC **Print-only.** It writes nothing and sends nothing. The widget `write` exists only to match the other report
# MAGIC notebooks; `true` is refused. The real AAR is unknown (plan D1): the `aar` you pass is a label on the result, not a fact.
# MAGIC A 15-minute bin with no touchdown is **unknown**, not zero, unless its day is listed in `covered_days`.

# COMMAND ----------
dbutils.widgets.text("stream_schema", "skywatch.stream")
dbutils.widgets.text("apt_icao", "KATL")
dbutils.widgets.text("aar", "")                 # landings per hour; required, no default (D1 is open)
dbutils.widgets.text("since_date", "")          # optional yyyy-mm-dd: only forecast runs scored on/after this day
dbutils.widgets.text("covered_days", "")        # optional comma list yyyy-mm-dd: days whose touchdown data is complete
dbutils.widgets.dropdown("write", "false", ["false", "true"])
STREAM, APT_ICAO = dbutils.widgets.get("stream_schema"), dbutils.widgets.get("apt_icao")
AAR_TXT, SINCE = dbutils.widgets.get("aar").strip(), dbutils.widgets.get("since_date").strip()
COVERED = [d.strip() for d in dbutils.widgets.get("covered_days").split(",") if d.strip()]
if dbutils.widgets.get("write") == "true":
    raise ValueError("m3_replay_report is print-only; there is nothing to write. Leave write = false.")
if not AAR_TXT:
    raise ValueError("set the `aar` widget (landings per hour). The real AAR is not known yet (plan D1).")
AAR = float(AAR_TXT)
spark.conf.set("spark.sql.session.timeZone", "UTC")     # score_demand.py bins in UTC; keep both sides the same

# COMMAND ----------
from lib import warning_inputs as wi
from lib import warning_rule as wr

# COMMAND ----------
# MAGIC %md ## 1. Forecast runs

# COMMAND ----------
since_sql = f"AND scored_at >= '{SINCE}'" if SINCE else ""
fc = spark.sql(f"""
  SELECT scored_at, bin_start_ts, horizon_step, predicted_mean, predicted_q90
  FROM {STREAM}.demand_forecast
  WHERE apt_icao = '{APT_ICAO}' {since_sql}
""").toPandas()
rows = fc.astype(object).where(fc.notna(), None).to_dict("records")
rows = [{**r, "scored_at": r["scored_at"].to_pydatetime(), "bin_start_ts": r["bin_start_ts"].to_pydatetime()} for r in rows]
runs = wi.build_runs(rows)
run_days = sorted({r["scored_at"].date() for r in runs})
print(f"{len(runs)} forecast runs on {len(run_days)} days: {run_days[:1]}..{run_days[-1:]}")
if not runs:
    dbutils.notebook.exit("no forecast runs")

# COMMAND ----------
# MAGIC %md ## 2. What really landed (confirmed touchdowns only)

# COMMAND ----------
td = spark.sql(f"""
  SELECT touchdown_ts FROM {STREAM}.gold_touchdowns
  WHERE apt_icao = '{APT_ICAO}' AND touchdown_confidence = 'confirmed'
""").toPandas()
actual = wi.build_actual_by_bin((t.to_pydatetime() for t in td["touchdown_ts"]), covered_days=COVERED)
print(f"{len(td):,} confirmed touchdowns -> {len(actual):,} bins with data; covered days declared: {COVERED or 'none'}")

# COMMAND ----------
# MAGIC %md ## 3. Replay and judge

# COMMAND ----------
out = wr.replay(runs, actual, AAR, days=len(COVERED) or None)
j = out["judged"]
print(f"AAR {AAR:g}/h -> capacity {j['capacity_per_bin']:g} per 15 min   (AAR is an input, not a verified value)")
states = {}
for _, s in out["states"]:
    states[s] = states.get(s, 0) + 1
print("states over the runs:", states)
print(f"messages {j['n_notifications']}: true {j['true']}, false {j['false']}, unjudged {j['unjudged']}")
print(f"overload bins {j['n_overloads']}: caught {j['caught']}, missed {j['missed']}")
fmt = lambda v: "n/a" if v is None else f"{v:.2f}"
print(f"precision {fmt(j['precision'])} | recall {fmt(j['recall'])} | false per day {fmt(j['false_per_day'])}")
if len(run_days) < 7:
    print(f"INSUFFICIENT DATA for plan gate C: {len(run_days)} day(s) of forecast runs, need at least 7. "
          "Report these numbers as a replay, not as a result.")
for n in out["notifications"]:
    print("  message at", n.at, "first over bin", n.first_over_bin)
dbutils.notebook.exit(f"aar={AAR:g} runs={len(runs)} msgs={j['n_notifications']} true={j['true']} false={j['false']} "
                      f"unjudged={j['unjudged']}")
