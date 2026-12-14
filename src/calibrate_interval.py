# Databricks notebook source
# MAGIC %md
# MAGIC # M1 range for the live champion (docs/M1_RANGE_SHIP_PLAN.md, step 2)
# MAGIC
# MAGIC Sets the +/- half-width for `eta_touchdown@champion` from the model's OWN errors on days it never trained on.
# MAGIC "Never trained on" is read from `bronze_aircraft._ingest_ts` against the model version's creation time.
# MAGIC Decision D5 (option A): the older unseen days calibrate the width; the newest 3 unseen days only check it.
# MAGIC **Prints only, unless the widget `write` is `true`**; then it appends one row to `<catalog>.ml.eta_interval`.
# MAGIC It changes no model, alias or prediction table.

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
TABLE = f"{CATALOG}.ml.eta_interval"

# COMMAND ----------
# MAGIC %run ./eta_features

# COMMAND ----------
import mlflow
import pandas as pd
from mlflow import MlflowClient
from pyspark.sql import functions as F

from lib import dq
from lib import range_ship as rs

mlflow.set_registry_uri("databricks-uc")
mv = MlflowClient().get_model_version_by_alias(MODEL_NAME, ALIAS)
VERSION = int(mv.version)
CREATED = pd.Timestamp(int(mv.creation_timestamp), unit="ms")      # UTC, naive
model = mlflow.lightgbm.load_model(f"models:/{MODEL_NAME}@{ALIAS}")
print(f"{MODEL_NAME}@{ALIAS} = v{VERSION}, created {CREATED} UTC")

# COMMAND ----------
# MAGIC %md ## 1. Which days did this version never see?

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
print(f"{len(first_ingest)} days | seen by v{VERSION}: {len(seen)} | not seen: {len(unseen)}")

# COMMAND ----------
# MAGIC %md ## 2. Rows for the unseen days (same filters as the experiment runner), dense days only

# COMMAND ----------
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
per_day = pdf.groupby("obs_date").size()
thin = [d for d in unseen if per_day.get(d, 0) < dq.MIN_TRAINING_ROWS]
usable = [d for d in unseen if d not in thin]
print(f"rows per unseen day: min {per_day.min()}, max {per_day.max()} | thin, left out: {thin}")
calib_days, check_days = rs.split_unseen(usable, N_CHECK)
rs.check_unseen([*calib_days, *check_days], seen)        # last guard: stops if v9 saw any of them
print(f"calibrate on {len(calib_days)} days: {calib_days[0]} .. {calib_days[-1]}")
print(f"check on {len(check_days)} days: {check_days}")

# COMMAND ----------
# MAGIC %md ## 3. Half-width and coverage

# COMMAND ----------
res = rs.calibrate(pdf, list(ETA_FEATURES), ETA_TARGET, model, calib_days, check_days)
display(pd.DataFrame(res["check"]).round(3))
print(f"half-width {res['halfwidth_min']:.3f} min from {res['n_errors']:,} errors (MAE {res['calib_mae']:.3f})")
print(f"check coverage {100 * res['check_coverage']:.1f} % on {res['check_n']:,} rows "
      f"(target 80 %, floor {rs.COVERAGE_FLOOR_PCT} %)")
print("coverage row:", rs.coverage_row(res["check_covered"], res["check_n"]))

# COMMAND ----------
# MAGIC %md ## 4. Write one row (only if `write` = true)

# COMMAND ----------
row = pd.DataFrame([{
    "model_version": VERSION, "halfwidth_min": float(res["halfwidth_min"]), "target_coverage": 0.80,
    "n_errors": res["n_errors"], "calibrated_on_days": ",".join(calib_days), "check_days": ",".join(check_days),
    "check_coverage": float(res["check_coverage"]), "source": "champion_calibration",
    "created_at": pd.Timestamp.now("UTC").tz_localize(None),
}])
if not WRITE:
    print("write = false: nothing written. Review the numbers, then rerun with write = true.")
    display(row)
else:
    if spark.catalog.tableExists(TABLE) and spark.table(TABLE).where(F.col("model_version") == VERSION).count():
        raise RuntimeError(f"{TABLE} already has a row for v{VERSION}; delete it on purpose before a new one")
    spark.createDataFrame(row).write.mode("append").option("mergeSchema", "true").saveAsTable(TABLE)
    print(f"wrote 1 row to {TABLE}")
dbutils.notebook.exit(f"v{VERSION} half {res['halfwidth_min']:.3f} min; check coverage {100 * res['check_coverage']:.1f} %; "
                      f"written={WRITE}")
