# Databricks notebook source
# MAGIC %md
# MAGIC # M1 range width for a retrained model, cross-fitted (docs/RANGE_WIDTH_PLAN.md, step 1 built offline)
# MAGIC
# MAGIC The registered model trained on every day except the test day, so no unseen days exist to calibrate on. This notebook builds the
# MAGIC width from **out-of-fold** errors instead: 5 year-stratified day folds over the usable days (`gold_day_quality`, test day excluded),
# MAGIC each fold fitted on ALL other days (thin days too) with the registered model's own parameters and tree count. Width =
# MAGIC `lib.intervals.halfwidth` of the pooled out-of-fold absolute errors (target 0.80). The independent check is the **registered model
# MAGIC itself** on the test day, a day in no fold. **Accepted only if that coverage is at least 70 %** (integer comparison); otherwise no row.
# MAGIC The design and this rule are frozen (RANGE_WIDTH_PLAN section 8).
# MAGIC
# MAGIC **Prints only, unless `write` is `true`**; then it appends ONE row to `<catalog>.ml.eta_interval` (source `crossfit_calibration`), only if
# MAGIC accepted and only if that model version has no row yet. It changes no model, alias or prediction table.
# MAGIC Refuses (named error) if `gold_day_quality` is missing, empty or stale.

# COMMAND ----------
# MAGIC %pip install -q lightgbm mlflow
# MAGIC %restart_python

# COMMAND ----------
dbutils.widgets.text("stream_schema", "skywatch.stream")
dbutils.widgets.text("model_name", "skywatch.ml.eta_touchdown")
dbutils.widgets.text("model_alias", "challenger")
dbutils.widgets.text("test_date", "2026-09-01")
dbutils.widgets.text("folds", "5")
dbutils.widgets.text("seed", "1")                     # the LightGBM seed; the fold layout seed is frozen (42)
dbutils.widgets.dropdown("write", "false", ["false", "true"])
# Bands (docs/RANGE_BANDS_PLAN.md): a width per band of predicted minutes. Off by default, so the frozen constant-width run above is unchanged.
dbutils.widgets.dropdown("bands", "false", ["false", "true"])
dbutils.widgets.dropdown("bands_rule_approved", "false", ["false", "true"])   # writing bands needs the user's approval of the PROPOSED rule, stated here
STREAM, MODEL_NAME, ALIAS, TEST_DATE = (dbutils.widgets.get(k) for k in
                                        ("stream_schema", "model_name", "model_alias", "test_date"))
FOLDS, SEED, WRITE = int(dbutils.widgets.get("folds")), int(dbutils.widgets.get("seed")), dbutils.widgets.get("write") == "true"
BANDS = dbutils.widgets.get("bands") == "true"
RULE_APPROVED = dbutils.widgets.get("bands_rule_approved") == "true"
CATALOG = STREAM.split(".")[0]
TABLE = f"{CATALOG}.ml.eta_interval"
BAND_TABLE = f"{CATALOG}.ml.eta_interval_band"
QUALITY_TABLE = f"{STREAM}.gold_day_quality"

# COMMAND ----------
# MAGIC %run ./eta_features

# COMMAND ----------
import lightgbm as lgb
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
if (mv.tags or {}).get("model_flavor", "lightgbm") != "lightgbm":
    raise RuntimeError(f"v{VERSION} is not a lightgbm model; the cross-fit refits LightGBM folds")
model = mlflow.lightgbm.load_model(f"models:/{MODEL_NAME}@{ALIAS}")
params = {k: v for k, v in model.get_params().items() if v is not None}     # the registered model's own parameters and tree count
print(f"{MODEL_NAME}@{ALIAS} = v{VERSION} | n_estimators {params.get('n_estimators')} | test day {TEST_DATE} | write={WRITE}")

# COMMAND ----------
# MAGIC %md ## 1. Training frame (same filters as `train_eta` / `run_experiment`), every day

# COMMAND ----------
confirmed = (spark.table(f"{STREAM}.gold_touchdowns").where(F.col("touchdown_confidence") == "confirmed")
             .select("seg_id"))
sdf = add_eta_features(
    spark.table(f"{STREAM}.gold_arrival_tracks").join(confirmed, "seg_id")
    .where(F.col(ETA_TARGET).between(0.5, 40))
    .where(F.col("dist_to_apt_nm").isNotNull() & F.col("alt_ft").isNotNull())
    .where(F.col("gs_kt") > 60)
    .withColumn("obs_date", F.date_format("snapshot_ts", "yyyy-MM-dd"))
)
pdf = eta_pandas(sdf.select("seg_id", "obs_date", "snapshot_ts", ETA_TARGET, *ETA_FEATURES).toPandas())
FEATS = list(ETA_FEATURES)
frame_counts = {str(d): int(n) for d, n in pdf.groupby("obs_date").size().items()}
print(f"{len(pdf):,} rows on {len(frame_counts)} days")

# COMMAND ----------
# MAGIC %md ## 2. Day quality guard: refuse if `gold_day_quality` is missing or stale

# COMMAND ----------
if not spark.catalog.tableExists(QUALITY_TABLE):
    raise rs.DayQualityError(f"{QUALITY_TABLE} does not exist; build it before calibrating")
# A fresh recount with the table's own cut (days with at least 20 touchdowns). The frame also has month-end spill-over days
# (fewer than 20 touchdowns): they train, they are never usable or in the error set.
COUNTED = {str(r.day): int(r.training_rows) for r in spark.sql(dq.day_counts_sql(STREAM, 20)).toPandas().itertuples()}
usable_days = rs.check_day_quality(spark.table(QUALITY_TABLE).toPandas(), COUNTED, frame_counts, TEST_DATE)
pool = [d for d in usable_days if d != TEST_DATE]
thin = sorted(set(frame_counts) - set(usable_days))
print(f"usable days {len(usable_days)} (pool {len(pool)} + test day) | thin days, train only: {len(thin)}")

# COMMAND ----------
# MAGIC %md ## 3. Cross-fit width and the independent check

# COMMAND ----------
def fit_fn(train):
    m = lgb.LGBMRegressor(**{**params, "random_state": SEED, "n_jobs": -1, "verbose": -1})
    m.fit(train[FEATS], train[ETA_TARGET], categorical_feature=[FEATS.index(c) for c in ETA_CAT])
    return m


res = rs.crossfit_width(pdf, FEATS, ETA_TARGET, fit_fn, model, usable_days, TEST_DATE,
                        k=FOLDS, seed=rs.CROSSFIT_FOLD_SEED)
display(pd.DataFrame(res["per_day"]).round(3))
display(pd.DataFrame([{"year": y, **v} for y, v in res["by_year"].items()]).round(3))
print(f"half-width {res['halfwidth_min']:.4f} min from {res['n_errors']:,} out-of-fold errors (MAE {res['oof_mae']:.3f}); "
      f"v9 for reference: 2.2765")
print(f"check: v{VERSION} on {TEST_DATE}: {res['check_covered']:,} of {res['check_n']:,} inside = "
      f"{100 * res['check_coverage']:.1f} % (target 80 %, floor {rs.COVERAGE_FLOOR_PCT} %; ONE check day)")
FROZEN = FOLDS == rs.CROSSFIT_FOLDS                   # a different fold count is an exploration: never written
ACCEPTED = rs.accept_width(res["check_covered"], res["check_n"]) and FROZEN
print("VERDICT:", "ACCEPTED" if ACCEPTED else "REJECTED: no row will be written"
      + ("" if FROZEN else f" (folds {FOLDS} is not the frozen {rs.CROSSFIT_FOLDS})"))

# COMMAND ----------
# MAGIC %md
# MAGIC ## 3b. Widths per band of predicted minutes (only if `bands` = true; the acceptance rule is PROPOSED, not frozen)
# MAGIC Fitted on the same pooled out-of-fold errors, by the frozen bands (< 5, 5-10, 10-20, 20+ minutes), widths never falling with the prediction.
# MAGIC The check is the registered model on the test day, per band: accepted only if overall coverage is at least 70 % and every band with at
# MAGIC least 200 rows is at least 70 %; a band above 90 % is reported as too wide, not failed (a ceiling on one day mostly measures day noise).
# MAGIC One check day, so a pass is one reading, not a benchmark.

# COMMAND ----------
BANDS_ACCEPTED, bt = False, []
if BANDS:
    bt = rb.band_table(res["oof_pred"], res["oof_abs_err"])
    bands = [r["halfwidth_min"] for r in bt]
    t_day = pdf[pdf["obs_date"] == TEST_DATE]
    chk = rb.band_coverage(model.predict(t_day[FEATS]), t_day[ETA_TARGET], bands)
    verdict = rb.accept_bands(chk)
    display(pd.DataFrame([{**r, "constant_halfwidth": float(res["halfwidth_min"])} for r in bt]).round(3))
    display(pd.DataFrame(verdict["per_band"]).round(3))
    print(f"band widths {[round(w, 3) for w in bands]} (constant {res['halfwidth_min']:.3f}); check on {TEST_DATE}: overall {100 * verdict['overall']:.1f} %")
    BANDS_ACCEPTED = verdict["accepted"] and FROZEN
    print("BANDS VERDICT:", "ACCEPTED" if BANDS_ACCEPTED else "REJECTED: no band rows will be written; " + "; ".join(verdict["reasons"]),
          f"| bands above 90 % (too wide, information): {verdict['wide']}")

# COMMAND ----------
# MAGIC %md ## 4. Write one row (only if `write` = true AND accepted AND no row for this version)

# COMMAND ----------
row = pd.DataFrame([{
    "model_version": VERSION, "halfwidth_min": float(res["halfwidth_min"]), "target_coverage": rs.CROSSFIT_TARGET,
    "n_errors": res["n_errors"], "calibrated_on_days": ",".join(pool), "check_days": TEST_DATE,
    "check_coverage": float(res["check_coverage"]), "source": rs.CROSSFIT_SOURCE,
    "created_at": pd.Timestamp.now("UTC").tz_localize(None),
}])
if not (WRITE and ACCEPTED):
    print(f"nothing written (write={WRITE}, accepted={ACCEPTED}). Review the numbers, then rerun with write = true.")
    display(row)
if WRITE and ACCEPTED:
    if spark.catalog.tableExists(TABLE) and spark.table(TABLE).where(F.col("model_version") == VERSION).count():
        raise RuntimeError(f"{TABLE} already has a row for v{VERSION}; delete it on purpose before a new one")
    spark.createDataFrame(row).write.mode("append").option("mergeSchema", "true").saveAsTable(TABLE)
    print(f"wrote 1 row to {TABLE}")
# COMMAND ----------
# MAGIC %md ## 4b. Write the four band rows (only if `write`, `bands`, an accepted check, the approved rule, and no band rows for this version)

# COMMAND ----------
BAND_NOTE = ""
if BANDS:
    if WRITE and BANDS_ACCEPTED:
        if not RULE_APPROVED:
            raise RuntimeError("the band acceptance rule is PROPOSED: set bands_rule_approved=true only after the user has approved it in writing")
        if spark.catalog.tableExists(BAND_TABLE) and spark.table(BAND_TABLE).where(F.col("model_version") == VERSION).count():
            raise RuntimeError(f"{BAND_TABLE} already has band rows for v{VERSION}; delete them on purpose before new ones")
        now_ = pd.Timestamp.now("UTC").tz_localize(None)
        band_rows = pd.DataFrame([{"model_version": VERSION, **r, "target_coverage": rs.CROSSFIT_TARGET, "n_errors": res["n_errors"],
                                   "check_days": TEST_DATE, "check_coverage": float(verdict["overall"]), "source": rb.SOURCE, "created_at": now_}
                                  for r in bt])
        spark.createDataFrame(band_rows.astype(object).where(band_rows.notna(), None)).write.mode("append").option("mergeSchema", "true").saveAsTable(BAND_TABLE)
        print(f"wrote {len(band_rows)} band rows to {BAND_TABLE}")
    else:
        print(f"no band rows written (write={WRITE}, accepted={BANDS_ACCEPTED})")
    BAND_NOTE = f"; bands {[round(r['halfwidth_min'], 2) for r in bt]} overall {100 * verdict['overall']:.1f} % accepted={BANDS_ACCEPTED} written={WRITE and BANDS_ACCEPTED and RULE_APPROVED}"
dbutils.notebook.exit(f"v{VERSION} half {res['halfwidth_min']:.3f} min; check coverage {100 * res['check_coverage']:.1f} % "
                      f"on {TEST_DATE}; accepted={ACCEPTED}; written={WRITE and ACCEPTED}" + BAND_NOTE)
