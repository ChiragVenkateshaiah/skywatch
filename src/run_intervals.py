# Databricks notebook source
# MAGIC %md
# MAGIC # M1 prediction ranges (`experiments/m1_intervals.yml`, docs/M1_UNCERTAINTY_PLAN.md)
# MAGIC
# MAGIC Cross-fits the point model on the 30 pool days (5 day-folds), fits N / C / Q, measures coverage and width
# MAGIC on the 8 held-out days, and applies the frozen rule (`lib.intervals.judge`). One seed is saved at a time
# MAGIC (a quota stop loses at most one seed). Writes only its results table and `<catalog>.ml.experiment_runs`;
# MAGIC changes no model alias.

# COMMAND ----------
# MAGIC %pip install -q lightgbm pyyaml
# MAGIC %restart_python

# COMMAND ----------
dbutils.widgets.text("spec", "m1_intervals")
SPEC = dbutils.widgets.get("spec")

# COMMAND ----------
# MAGIC %run ./eta_features

# COMMAND ----------
import os

import lightgbm as lgb
import mlflow
import pandas as pd
from pyspark.sql import functions as F

from lib import intervals as iv
from lib.experiments import checkpoint
from lib.intervals_fit import run_seed

s = iv.load_spec(os.path.join(os.getcwd(), "..", "experiments", f"{SPEC}.yml"))
days = sorted(s.test + s.pool)
CATALOG, TARGET = s.results_table.split(".")[0], ETA_TARGET
print(f"{s.name} | spec {s.spec_hash} | {len(s.pool)} pool + {len(s.test)} test days | seeds {s.seeds}")

# COMMAND ----------
confirmed = (spark.table(f"{s.schema}.gold_touchdowns").where(F.col("touchdown_confidence") == "confirmed")
             .select("seg_id"))
sdf = add_eta_features(
    spark.table(f"{s.schema}.gold_arrival_tracks").join(confirmed, "seg_id")
    .where(F.col(TARGET).between(0.5, 40))
    .where(F.col("dist_to_apt_nm").isNotNull() & F.col("alt_ft").isNotNull())
    .where(F.col("gs_kt") > 60)
    .withColumn("obs_date", F.date_format("snapshot_ts", "yyyy-MM-dd"))
    .where(F.col("obs_date").isin(days))
).withColumn("baseline_pred", F.col("dist_to_apt_nm") / F.col("gs_kt") * 60)
pdf = eta_pandas(sdf.select("seg_id", "obs_date", "snapshot_ts", TARGET, "baseline_pred", *ETA_FEATURES).toPandas())
per_day = pdf.groupby("obs_date").size()
missing = [d for d in days if per_day.get(d, 0) < 3000]
print(f"{len(pdf):,} rows | {per_day.size} days | thin or missing: {missing}")
if missing:
    dbutils.notebook.exit(f"NOT READY: {len(missing)} listed days have fewer than 3000 rows — nothing was fitted")
data_rows = int(len(pdf))

# COMMAND ----------
mlflow.set_registry_uri("databricks-uc")
model_name, alias = s.params_from.split("@")
params = {k: v for k, v in mlflow.lightgbm.load_model(f"models:/{model_name}@{alias}").get_params().items()
          if v is not None}
cat_idx = [ETA_FEATURES.index(c) for c in ETA_CAT]
folds = iv.day_folds(s.pool, s.folds, s.fold_seed)
print("fold sizes", [len(f) for f in folds])

done = set()
if spark.catalog.tableExists(s.results_table):
    prior = spark.table(s.results_table).select("seed", "data_rows", "spec_hash").distinct().toPandas()
    assert set(prior.spec_hash) <= {s.spec_hash}, "the spec changed after the first fit: use a new results_table"
    checkpoint.check_data(set(prior.data_rows), data_rows)
    done = {int(x) for x in prior.seed}
todo = [x for x in s.seeds if x not in done]
print(f"checkpoint: {len(done)}/{len(s.seeds)} seeds done | this run: {todo}")

for seed in todo:
    base = {**params, "random_state": seed, "n_jobs": -1, "verbose": -1}

    def fit_point(X, y, base=base):
        return lgb.LGBMRegressor(**base).fit(X, y, categorical_feature=cat_idx)

    def fit_quantile(X, y, alpha, base=base):
        return lgb.LGBMRegressor(**{**base, "objective": "quantile", "alpha": alpha}).fit(
            X, y, categorical_feature=cat_idx)

    rows = run_seed(pdf, list(ETA_FEATURES), TARGET, s.pool, s.test, folds, fit_point, fit_quantile)
    out = pd.DataFrame(rows).assign(experiment=s.name, spec_hash=s.spec_hash, seed=seed, data_rows=data_rows)
    spark.createDataFrame(out).write.mode("append").saveAsTable(s.results_table)      # the checkpoint
    print(f"saved seed {seed}", flush=True)

# COMMAND ----------
# MAGIC %md ## Verdict — the frozen rule, computed by code

# COMMAND ----------
res = spark.table(s.results_table).toPandas()
results = iv.to_day_results(res.to_dict("records"))
ship, text = iv.judge(results)
display(res.groupby(["day", "arm"])[["coverage", "width"]].mean().round(3).reset_index())
print(text)

run_row = pd.DataFrame([{"experiment": s.name, "spec_hash": s.spec_hash, "source": "adsbx",
                         "run_at": pd.Timestamp.now("UTC").tz_localize(None), "data_rows": data_rows,
                         "n_fits": len(s.seeds) * (s.folds + 3), "passed": ship != "N", "verdict": text}])
spark.createDataFrame(run_row).write.mode("append").option("mergeSchema", "true").saveAsTable(f"{CATALOG}.ml.experiment_runs")
dbutils.notebook.exit(text)
