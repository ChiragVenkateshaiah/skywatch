# Databricks notebook source
# MAGIC %md
# MAGIC # SkyWatch — as-of scoring of a collection window (docs/COLLECTION_WINDOW_PLAN.md)
# MAGIC
# MAGIC After a live collection window, reconstruct what Model 1 and Model 2 **would have said** at each moment, using only data at or before that
# MAGIC moment, so the predictions have real outcomes from the same window. This is a **replay on live data**, never live scoring: every row says
# MAGIC `window_replay_live_asof`, and the rows go to **their own tables** (`<catalog>.ml.window_predictions`, `window_demand_forecast`,
# MAGIC `window_predictions_scored`), never to `predictions` / `demand_forecast`, so the App is unchanged.
# MAGIC
# MAGIC **Prints only, unless `write` is `true`.** Changes no model, alias, width or table the App reads. The logic is `lib/window_asof.py` and
# MAGIC `lib/window_checks.py` (unit-tested, including the causality property: rows after T never change the answer at T).
# MAGIC
# MAGIC Model 2 is reconstructed only from 2 hours after the window start, because its context is the day's completed bins and a window only has data
# MAGIC from its own start. Coverage is reported on **one prediction per landing**, with n next to every rate; fewer than 200 landings is "insufficient data".

# COMMAND ----------
# MAGIC %pip install -q lightgbm mlflow scipy
# MAGIC %restart_python

# COMMAND ----------
# MAGIC %run ./eta_features

# COMMAND ----------
# MAGIC %run ./demand_lib

# COMMAND ----------
dbutils.widgets.text("stream_schema", "skywatch.stream")
dbutils.widgets.text("window_start", "")          # ISO UTC, for example 2026-12-31T19:00:00Z (when the poller run started)
dbutils.widgets.text("window_end", "")            # ISO UTC (when it ended)
dbutils.widgets.text("step_min", "10")
dbutils.widgets.text("first_after_min", "30")
dbutils.widgets.text("lead_out_min", "60")        # as-of times stop this long before the end, so every prediction has time to land
dbutils.widgets.text("freshness_min", "1")        # the production window since docs/STALE_AIRCRAFT_PLAN.md
dbutils.widgets.text("max_dist_nm", "120")
dbutils.widgets.text("poll_seconds", "14400")     # what the collection run was asked for (the completeness check)
dbutils.widgets.text("poll_interval_seconds", "15")
dbutils.widgets.text("apt_icao", "KATL")
dbutils.widgets.text("horizon_bins", "12")
dbutils.widgets.dropdown("write", "false", ["false", "true"])
STREAM = dbutils.widgets.get("stream_schema")
CATALOG = STREAM.split(".")[0]
ML = f"{CATALOG}.ml"
APT, H = dbutils.widgets.get("apt_icao"), int(dbutils.widgets.get("horizon_bins"))
FRESH, MAX_DIST = int(dbutils.widgets.get("freshness_min")), float(dbutils.widgets.get("max_dist_nm"))
WRITE = dbutils.widgets.get("write") == "true"

# COMMAND ----------
import datetime as dt

import mlflow
import numpy as np
import pandas as pd
from mlflow import MlflowClient
from pyspark.sql import functions as F

from lib import range_ship as rs
from lib import window_asof as wa
from lib import window_checks as wc

if not dbutils.widgets.get("window_start") or not dbutils.widgets.get("window_end"):
    raise ValueError("window_start and window_end are required (ISO UTC, e.g. 2026-12-31T19:00:00Z): they come from the collection run's start and end")
W0 = dt.datetime.fromisoformat(dbutils.widgets.get("window_start").replace("Z", "+00:00")).astimezone(dt.timezone.utc)   # always UTC: the SQL below formats it as UTC
W1 = dt.datetime.fromisoformat(dbutils.widgets.get("window_end").replace("Z", "+00:00")).astimezone(dt.timezone.utc)
if W0.date() != W1.date():
    raise ValueError("a window must lie inside one UTC day (Model 2 works on the day's 15-minute bins); run two windows or shorten it")
TIMES = wa.asof_times(W0, W1, step_min=int(dbutils.widgets.get("step_min")), first_after_min=int(dbutils.widgets.get("first_after_min")),
                      lead_out_min=int(dbutils.widgets.get("lead_out_min")))
TIMES2 = wa.demand_valid_times(TIMES, W0)
print(f"window {W0:%Y-%m-%d %H:%M} to {W1:%H:%M} UTC | {len(TIMES)} Model 1 as-of times ({TIMES[0]:%H:%M} to {TIMES[-1]:%H:%M}) | "
      f"{len(TIMES2)} Model 2 times | write={WRITE} | kind={wa.RUN_KIND}")

# COMMAND ----------
# MAGIC %md ## 1. Data checks: did the window collect what it was asked to?

# COMMAND ----------
tracks_win = (spark.table(f"{STREAM}.gold_tracks").filter(f"snapshot_ts >= timestamp('{W0:%Y-%m-%d %H:%M:%S}') AND snapshot_ts <= timestamp('{W1:%Y-%m-%d %H:%M:%S}')")
              .select("icao", "snapshot_ts"))
n_snaps = tracks_win.select("snapshot_ts").distinct().count()
expected = wc.expected_polls(float(dbutils.widgets.get("poll_seconds")), float(dbutils.widgets.get("poll_interval_seconds")))
health = wc.poll_health(written=n_snaps, errors=0, expected=expected)   # poll errors are in the poller run's own log; here only what landed in Gold
cadence = wc.cadence_report(tracks_win.toPandas())
print(f"distinct snapshots in Gold: {n_snaps} of {expected} expected polls -> {health['verdict']} (completeness {health['completeness']:.0%}; poll errors not visible here)")
print(f"cadence per aircraft: {cadence}")
if n_snaps == 0:
    dbutils.notebook.exit("no data in the window: nothing to reconstruct")

# COMMAND ----------
# MAGIC %md ## 2. Model 1 as of each time

# COMMAND ----------
mlflow.set_registry_uri("databricks-uc")
M1_NAME, M1_ALIAS = f"{ML}.eta_touchdown", "champion"
mv1 = MlflowClient().get_model_version_by_alias(M1_NAME, M1_ALIAS)
M1_VERSION = int(mv1.version)
sig_cols = [s["name"] for s in mlflow.models.get_model_info(f"models:/{M1_NAME}@{M1_ALIAS}").signature.inputs.to_dict()]
if sig_cols != ETA_FEATURES:
    raise ValueError(f"train/serve feature drift:\n  model expects {sig_cols}\n  eta_features gives {ETA_FEATURES}")
model1 = mlflow.lightgbm.load_model(f"models:/{M1_NAME}@{M1_ALIAS}")
_w = spark.table(f"{ML}.eta_interval").select("model_version", "halfwidth_min").toPandas().to_dict("records") if spark.catalog.tableExists(f"{ML}.eta_interval") else []
HALF = rs.pick_halfwidth(_w, M1_VERSION)
print(f"Model 1 {M1_NAME}@{M1_ALIAS} = v{M1_VERSION}; range width {'none' if HALF is None else f'{HALF:.3f} min'}")

parts = []
for T in TIMES:
    sdf = add_eta_features(spark.sql(wa.inbound_sql(STREAM, FRESH, MAX_DIST, asof_ts=T)))
    pdf = eta_pandas(sdf.select("icao", "callsign", "ac_type", "apt_icao", "snapshot_ts", "lat", "lon", *ETA_FEATURES).toPandas())
    if len(pdf) == 0:
        continue
    pdf["predicted_eta_min"] = model1.predict(pdf[ETA_FEATURES]).clip(min=0)
    pdf["predicted_touchdown_ts"] = pdf["snapshot_ts"] + pd.to_timedelta(pdf["predicted_eta_min"], unit="m")
    lo, hi, half = rs.range_for(pdf["predicted_eta_min"], HALF)
    pdf["eta_lo_min"], pdf["eta_hi_min"], pdf["halfwidth_min"] = (lo, hi, half) if lo is not None else (np.nan, np.nan, np.nan)
    pdf["asof_ts"] = pd.Timestamp(T).tz_convert("UTC").tz_localize(None)
    parts.append(pdf[["asof_ts", "icao", "callsign", "ac_type", "snapshot_ts", "lat", "lon", "dist_to_apt_nm", "predicted_eta_min",
                      "predicted_touchdown_ts", "eta_lo_min", "eta_hi_min", "halfwidth_min"]])
if not parts:
    dbutils.notebook.exit("no inbound aircraft at any as-of time: nothing to reconstruct")
preds = pd.concat(parts, ignore_index=True)
preds["model_version"] = M1_VERSION
print(f"Model 1: {len(preds)} predictions over {preds['asof_ts'].nunique()} as-of times (about {len(preds) / preds['asof_ts'].nunique():.0f} aircraft each)")

# COMMAND ----------
# MAGIC %md ## 3. Model 2 as of each time (only once its context tail is real data)

# COMMAND ----------
M2_NAME, M2_ALIAS = f"{ML}.demand_forecast", "champion"
mv2 = MlflowClient().get_model_version_by_alias(M2_NAME, M2_ALIAS)
M2_VERSION = int(mv2.version)
model2 = mlflow.pyfunc.load_model(f"models:/{M2_NAME}@{M2_ALIAS}")
tds = (spark.table(f"{STREAM}.gold_touchdowns").filter(f"apt_icao = '{APT}'")
       .filter(f"touchdown_ts >= timestamp('{W0:%Y-%m-%d %H:%M:%S}') AND touchdown_ts <= timestamp('{W1:%Y-%m-%d %H:%M:%S}')")
       .select("icao", "touchdown_ts").toPandas())
slot_counts = {}
for ts_ in tds["touchdown_ts"]:
    slot_counts[ts_.hour * 4 + ts_.minute // 15] = slot_counts.get(ts_.hour * 4 + ts_.minute // 15, 0) + 1
rows = []
for T in TIMES2:
    day, slot, dow = wa.demand_asof(T)
    context = wa.demand_context(slot_counts, slot)
    pred = model2.predict(pd.DataFrame([{"context": context, "dow": dow, "horizon": H}])).iloc[0]
    day_start = dt.datetime.combine(day, dt.time(0, 0))
    for i in range(H):
        rows.append({"asof_ts": pd.Timestamp(T).tz_convert("UTC").tz_localize(None), "bin_start_ts": pd.Timestamp(day_start + dt.timedelta(minutes=15 * (slot + i))),
                     "horizon_step": i, "predicted_q10": float(pred["q10"][i]), "predicted_q50": float(pred["q50"][i]),
                     "predicted_q90": float(pred["q90"][i]), "predicted_mean": float(pred["mean"][i]), "model_version": M2_VERSION})
fc = pd.DataFrame(rows)
print(f"Model 2 {M2_NAME}@{M2_ALIAS} = v{M2_VERSION}: {len(fc)} forecast bins over {len(TIMES2)} as-of times")

# COMMAND ----------
# MAGIC %md ## 4. Outcomes and the report (labelled: window replay on live data)

# COMMAND ----------
scored = wa.match_touchdowns(preds, tds)
one = wa.pick_one_per_landing(scored)
cov = wa.coverage_summary(one) if len(one) else wa.coverage_summary(pd.DataFrame({"error_min": [], "halfwidth_min": [], "dist_to_apt_nm": []}))
counts_by_bin = {pd.Timestamp(dt.datetime.combine(W0.date(), dt.time(0, 0)) + dt.timedelta(minutes=15 * s)): n for s, n in slot_counts.items()}
m2 = wa.forecast_vs_actual(fc, counts_by_bin, data_end=pd.Timestamp(W1).tz_convert("UTC").tz_localize(None)) if len(fc) else {"n": 0}
print(f"[{wa.RUN_KIND}] Model 1: {len(preds)} predictions, {len(scored)} with a known touchdown, {cov['n']} distinct landings")
print(f"[{wa.RUN_KIND}] range coverage: {cov['coverage']} on n={cov['n']} landings (target {cov['target_pct']} %, floor {cov['floor_pct']} %) -> {cov['verdict']}")
print(f"[{wa.RUN_KIND}] coverage by distance (n beside each): {cov['by_distance']}")
if len(one):
    print(f"[{wa.RUN_KIND}] Model 1 MAE {one['error_min'].abs().mean():.2f} min, bias {one['error_min'].mean():+.2f} min (one prediction per landing)")
print(f"[{wa.RUN_KIND}] Model 2 vs actual counts: {m2}")
SUMMARY = (f"{wa.RUN_KIND}: M1 {len(preds)} preds, {cov['n']} landings, coverage {cov['coverage']}, {cov['verdict']}; "
           f"M2 {m2.get('n')} bins mae {m2.get('mae')}; poll {health['verdict']} ({n_snaps}/{expected})")

# COMMAND ----------
# MAGIC %md ## 5. Write (only if `write` is true): three separate tables, replacing this window's rows

# COMMAND ----------
if not WRITE:
    dbutils.notebook.exit("print-only, nothing written | " + SUMMARY)


def put(table: str, pdf: pd.DataFrame) -> int:
    """Replace this window's rows (so a re-run does not duplicate them), then append. Every row carries the run kind and the window."""
    if pdf is None or len(pdf) == 0:
        return 0
    out = pdf.copy()
    out["run_kind"], out["window_start"], out["window_end"] = wa.RUN_KIND, pd.Timestamp(W0).tz_convert("UTC").tz_localize(None), pd.Timestamp(W1).tz_convert("UTC").tz_localize(None)
    full = f"{ML}.{table}"
    if spark.catalog.tableExists(full):
        spark.sql(f"DELETE FROM {full} WHERE window_start = timestamp('{W0:%Y-%m-%d %H:%M:%S}')")
    sdf = spark.createDataFrame(out)
    for c, dtype in out.dtypes.items():                          # pandas NaN -> SQL NULL (no width = no range), as score_eta does
        if str(dtype).startswith("float"):
            sdf = sdf.withColumn(c, F.when(F.isnan(F.col(c)), F.lit(None).cast("double")).otherwise(F.col(c)))
    sdf.write.mode("append").option("mergeSchema", "true").saveAsTable(full)
    return len(out)


n1, n2, n3 = put(wa.PREDICTIONS_TABLE, preds), put(wa.FORECAST_TABLE, fc), put(wa.SCORED_TABLE, scored)
dbutils.notebook.exit(f"wrote {n1} / {n2} / {n3} rows to {ML}.{wa.PREDICTIONS_TABLE} / {wa.FORECAST_TABLE} / {wa.SCORED_TABLE} | " + SUMMARY)
