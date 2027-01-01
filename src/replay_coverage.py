# Databricks notebook source
# MAGIC %md
# MAGIC # M1 range replay check (docs/M1_RANGE_SHIP_PLAN.md, decision D3b)
# MAGIC
# MAGIC The live coverage check in `monitor.py` needs scored live traffic, which the demo rarely has. This replay check
# MAGIC scores the champion on the newest days it never trained on, with the half-width stored in `<catalog>.ml.eta_interval`
# MAGIC for exactly this version, and applies the same coverage rule (70 % floor, 200 rows).
# MAGIC It appends rows with `check_type = coverage_replay` to `<catalog>.ml.model_health` (only if `write` is `true`).
# MAGIC It changes no model, alias, width or prediction table. Replayed data is labelled as a replay, never as live.

# COMMAND ----------
# MAGIC %pip install -q lightgbm mlflow
# MAGIC %restart_python

# COMMAND ----------
dbutils.widgets.text("stream_schema", "skywatch.stream")
dbutils.widgets.text("model_name", "skywatch.ml.eta_touchdown")
dbutils.widgets.text("model_alias", "champion")
dbutils.widgets.text("n_check", "3")
dbutils.widgets.dropdown("write", "false", ["false", "true"])
STREAM, MODEL_NAME, ALIAS = (dbutils.widgets.get(k) for k in ("stream_schema", "model_name", "model_alias"))
N_CHECK, WRITE = int(dbutils.widgets.get("n_check")), dbutils.widgets.get("write") == "true"
CATALOG = STREAM.split(".")[0]
INTERVAL_TABLE, HEALTH_TABLE = f"{CATALOG}.ml.eta_interval", f"{CATALOG}.ml.model_health"

# COMMAND ----------
# MAGIC %run ./eta_features

# COMMAND ----------
import mlflow
import pandas as pd
from mlflow import MlflowClient
from pyspark.sql import functions as F

from lib import dq
from lib import range_bands as rb
from lib import range_ship as rs

mlflow.set_registry_uri("databricks-uc")
mv = MlflowClient().get_model_version_by_alias(MODEL_NAME, ALIAS)
VERSION = int(mv.version)
CREATED = pd.Timestamp(int(mv.creation_timestamp), unit="ms")      # UTC, naive
model = mlflow.lightgbm.load_model(f"models:/{MODEL_NAME}@{ALIAS}")

widths = [r.asDict() for r in spark.table(INTERVAL_TABLE).where(F.col("model_version") == VERSION).collect()]
HALF = rs.pick_halfwidth(widths, VERSION)
if HALF is None:
    raise RuntimeError(f"{INTERVAL_TABLE} has no width for v{VERSION}; run skywatch_calibrate_interval first")
# docs/RANGE_BANDS_PLAN.md: if this version has a complete set of band widths, score_eta shows THAT range, so the replay must measure that range
BAND_TABLE = f"{CATALOG}.ml.eta_interval_band"
_band_rows = (spark.table(BAND_TABLE).select("model_version", "band", "halfwidth_min").toPandas().to_dict("records")
              if spark.catalog.tableExists(BAND_TABLE) else [])
BAND_WIDTHS = rb.pick_band_widths(_band_rows, VERSION)
WIDTH = BAND_WIDTHS if BAND_WIDTHS is not None else HALF
print(f"{MODEL_NAME}@{ALIAS} = v{VERSION}, created {CREATED} UTC, " + (f"band half-widths {[round(w, 3) for w in BAND_WIDTHS]} min" if BAND_WIDTHS is not None
      else f"stored half-width {HALF:.3f} min"))

# COMMAND ----------
# MAGIC %md ## 1. The newest days this version never saw (same rule as `calibrate_interval`)

# COMMAND ----------
days_pdf = spark.sql(f"""
  SELECT date_format(b.snapshot_ts, 'yyyy-MM-dd') AS day, min(b._ingest_ts) AS first_ingest
  FROM {STREAM}.bronze_aircraft b
  WHERE date_format(b.snapshot_ts, 'yyyy-MM-dd') IN (
      SELECT date_format(touchdown_ts, 'yyyy-MM-dd') FROM {STREAM}.gold_touchdowns
      GROUP BY 1 HAVING count(*) > 100)
  GROUP BY 1""").toPandas()
first_ingest = {r.day: pd.Timestamp(r.first_ingest).tz_localize(None) for r in days_pdf.itertuples()}
seen, unseen = rs.seen_split(first_ingest, CREATED)

confirmed = (spark.table(f"{STREAM}.gold_touchdowns").where(F.col("touchdown_confidence") == "confirmed")
             .select("seg_id"))
sdf = add_eta_features(
    spark.table(f"{STREAM}.gold_arrival_tracks").join(confirmed, "seg_id")
    .where(F.col(ETA_TARGET).between(0.5, 40))
    .where(F.col("dist_to_apt_nm").isNotNull() & F.col("alt_ft").isNotNull())
    .where(F.col("gs_kt") > 60)
    .withColumn("obs_date", F.date_format("snapshot_ts", "yyyy-MM-dd"))
    .where(F.col("obs_date").isin(unseen))
)
pdf = eta_pandas(sdf.select("seg_id", "obs_date", "snapshot_ts", ETA_TARGET, *ETA_FEATURES).toPandas())
per_day_rows = pdf.groupby("obs_date").size()
usable = [d for d in sorted(unseen) if per_day_rows.get(d, 0) >= dq.MIN_TRAINING_ROWS]
check_days = rs.check_unseen(usable[-N_CHECK:], seen)            # stops if the version saw any of them
print(f"{len(unseen)} unseen days, {len(usable)} usable; replay on {check_days}")

# COMMAND ----------
# MAGIC %md ## 2. Coverage per day and overall

# COMMAND ----------
now = pd.Timestamp.now("UTC").tz_localize(None)
per_day = rs.replay_per_day(pdf, list(ETA_FEATURES), ETA_TARGET, model, WIDTH, check_days)
rows = rs.coverage_health_rows(per_day, now, check="coverage_replay")
for r in rows:
    r["detail"] = (f"REPLAY v{VERSION}, " + (f"band widths {[round(w, 2) for w in BAND_WIDTHS]} min: " if BAND_WIDTHS is not None else f"width {HALF:.3f} min: ")
                   + r["detail"])
out = pd.DataFrame(rows)
display(out)

# COMMAND ----------
# MAGIC %md ## 3. Write (only if `write` = true)

# COMMAND ----------
if not WRITE:
    print("write = false: nothing written. Review the numbers, then rerun with write = true.")
else:
    spark.createDataFrame(out).write.mode("append").option("mergeSchema", "true").saveAsTable(HEALTH_TABLE)
    print(f"wrote {len(out)} rows to {HEALTH_TABLE}")
dbutils.notebook.exit(f"v{VERSION} replay {rows[0]['severity']}; {rows[0]['detail']}; written={WRITE}")
