# Databricks notebook source
# MAGIC %md
# MAGIC # Run one pre-registered experiment (`experiments/<name>.yml`)
# MAGIC
# MAGIC Reads the spec, fits every (fold, arm, seed) that is not yet in the spec's results table, saves
# MAGIC each fit as it ends (a quota stop loses at most one fit), then evaluates the rule written in the
# MAGIC spec. The spec's hash is stored with every row. Reads gold tables of the spec's schema; writes
# MAGIC only its results table and `<catalog>.ml.experiment_runs`; changes no model alias.
# MAGIC
# MAGIC Library: `src/lib/experiments` (spec, folds, rules, checkpoint, features), unit-tested.

# COMMAND ----------
# MAGIC %pip install -q lightgbm pyyaml
# MAGIC %restart_python

# COMMAND ----------
dbutils.widgets.text("experiment", "weather_exp4_prod_sky")
dbutils.widgets.text("folds_per_run", "0")          # 0 = every unfinished fold in this run
EXPERIMENT = dbutils.widgets.get("experiment")
FOLDS_PER_RUN = int(dbutils.widgets.get("folds_per_run"))

# COMMAND ----------
# MAGIC %run ./eta_features

# COMMAND ----------
import os

import lightgbm as lgb
import mlflow
import numpy as np
import pandas as pd
from pyspark.sql import functions as F

from lib import smoothing
from lib.experiments import checkpoint, rules, spec
from lib.experiments.features import add_calendar_features
from lib.weather import add_weather_features

exp = spec.load(os.path.join(os.getcwd(), "..", "experiments", f"{EXPERIMENT}.yml"))
print(f"{exp.name} | spec {exp.spec_hash} | source {exp.source} | {len(exp.days)} days | arms {list(exp.arms)} | "
      f"{len(exp.fits())} fits")
CATALOG = exp.results_table.split(".")[0]
TARGET = ETA_TARGET

# COMMAND ----------
confirmed = (spark.table(f"{exp.schema}.gold_touchdowns").where(F.col("touchdown_confidence") == "confirmed")
             .select("seg_id"))
tracks = spark.table(f"{exp.schema}.gold_arrival_tracks").join(confirmed, "seg_id")
# Smoothed motion features (docs/SMOOTHING_PLAN.md) are built here, on the WHOLE segment, BEFORE the filters below: a filter first
# would cut the history a later row sees, and live scoring has no such cut. Specs that add no smoothed column skip this loop.
for w in sorted(exp.smoothing_windows()):
    tracks = smoothing.add_smoothed_features(tracks, w)
SMOOTH_COLS = sorted({c for cols in exp.arms.values() for c in cols if c in smoothing.SMOOTH_COLUMNS})
sdf = add_eta_features(
    tracks
    .where(F.col(TARGET).between(0.5, 40))
    .where(F.col("dist_to_apt_nm").isNotNull() & F.col("alt_ft").isNotNull())
    .where(F.col("gs_kt") > 60)
    .withColumn("obs_date", F.date_format("snapshot_ts", "yyyy-MM-dd"))
    .where(F.col("obs_date").isin(exp.days))
).withColumn("baseline_pred", F.col("dist_to_apt_nm") / F.col("gs_kt") * 60)
pdf = eta_pandas(sdf.select("seg_id", "obs_date", "snapshot_ts", TARGET, "baseline_pred", *ETA_FEATURES, *SMOOTH_COLS).toPandas())
if exp.needs_weather():
    pdf = add_weather_features(pdf, spark.table(exp.weather_table).toPandas())
if exp.needs_calendar():
    pdf = add_calendar_features(pdf)

per_day = pdf.groupby("obs_date").size()
thin = [d for d in exp.days if per_day.get(d, 0) < exp.min_rows_per_day]
print(f"{len(pdf):,} rows | {per_day.size} days | thin or missing: {thin}")
if thin:
    dbutils.notebook.exit(f"NOT READY: {len(thin)} listed days have fewer than {exp.min_rows_per_day} rows — nothing was fitted")
data_rows = int(len(pdf))

# COMMAND ----------
mlflow.set_registry_uri("databricks-uc")
model_name, alias = exp.params_from.split("@")
params = {k: v for k, v in mlflow.lightgbm.load_model(f"models:/{model_name}@{alias}").get_params().items()
          if v is not None}

feats = {arm: list(ETA_FEATURES) + cols for arm, cols in exp.arms.items()}
done = set()
if spark.catalog.tableExists(exp.results_table):
    prior = spark.table(exp.results_table).select("fold", "arm", "seed", "data_rows", "spec_hash").distinct().toPandas()
    assert set(prior.spec_hash) <= {exp.spec_hash}, "the spec changed after the first fit: use a new results_table"
    checkpoint.check_data(set(prior.data_rows), data_rows)
    done = {(int(r.fold), r.arm, int(r.seed)) for r in prior.itertuples()}
todo = checkpoint.pending(exp.fits(), done)
run_folds = sorted({k for k, _, _ in todo})
run_folds = run_folds[:FOLDS_PER_RUN] if FOLDS_PER_RUN else run_folds
print(f"checkpoint: {len(done)}/{len(exp.fits())} fits done | this run: folds {run_folds}")

for k, arm, seed in [t for t in todo if t[0] in run_folds]:
    held, cols = exp.folds[k], feats[arm]
    train = pdf[~pdf.obs_date.isin(held)]
    if exp.arm_train_days.get(arm):          # a smaller training pool for this arm (learning-curve experiments)
        train = train[train.obs_date.isin(exp.arm_train_days[arm])]
    model = lgb.LGBMRegressor(**{**params, "random_state": seed, "n_jobs": -1, "verbose": -1})
    model.fit(train[cols], train[TARGET], categorical_feature=[cols.index(c) for c in ETA_CAT])
    rows = []
    for day in held:
        d = pdf[pdf.obs_date == day]
        rows.append({"experiment": exp.name, "spec_hash": exp.spec_hash, "fold": k, "day": day, "arm": arm,
                     "seed": seed, "n": int(len(d)),
                     "mae": float(np.abs(model.predict(d[cols]) - d[TARGET].to_numpy()).mean()),
                     "data_rows": data_rows})
    spark.createDataFrame(pd.DataFrame(rows)).write.mode("append").saveAsTable(exp.results_table)   # the checkpoint
    done.add((k, arm, seed))
    print(f"saved fold {k} arm {arm} seed {seed}  ({len(done)}/{len(exp.fits())})", flush=True)

if len(done) < len(exp.fits()):
    dbutils.notebook.exit(f"CHECKPOINT {len(done)}/{len(exp.fits())} fits done; run again to continue")

# COMMAND ----------
# MAGIC %md ## Verdict — the rule written in the spec

# COMMAND ----------
res = spark.table(exp.results_table).toPandas()
mae = res.groupby(["day", "arm"])["mae"].mean().unstack("arm")
gains = {arm: (mae[exp.baseline] - mae[arm]) / mae[exp.baseline] for arm in mae.columns if arm != exp.baseline}
display(mae.round(4).reset_index())

if exp.report_only:
    passed, text = None, "report only (no pass/fail): " + " | ".join(f"{a} {g.mean():+.1%}" for a, g in gains.items())
else:
    passed, text = rules.evaluate(exp.clauses, gains[exp.rule_arm].to_dict(), exp.groups)
    text = f"{'CONFIRMED' if passed else 'NOT CONFIRMED'} | {text}"
print(text)

run_row = pd.DataFrame([{"experiment": exp.name, "spec_hash": exp.spec_hash, "source": exp.source,
                         "run_at": pd.Timestamp.now("UTC").tz_localize(None), "data_rows": data_rows,
                         "n_fits": len(done), "passed": passed, "verdict": text}])
spark.createDataFrame(run_row).write.mode("append").option("mergeSchema", "true").saveAsTable(f"{CATALOG}.ml.experiment_runs")
dbutils.notebook.exit(text)
