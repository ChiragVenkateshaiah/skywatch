# Databricks notebook source
# MAGIC %md
# MAGIC # Weather experiment 4 — do visibility and ceiling help on the production source?
# MAGIC
# MAGIC Design and pass rule: `docs/WEATHER_PLAN.md` ("Experiment 4"), written before any fit.
# MAGIC B = the 18 features; S = B + visibility + ceiling. Leave-days-out over the 27 monthly days of
# MAGIC `skywatch.stream`, champion hyper-parameters, 3 seeds. Checkpointed per fit; reads production
# MAGIC tables, writes only `skywatch.ml.weather_prod_folds`; changes no model alias.

# COMMAND ----------
# MAGIC %pip install -q lightgbm
# MAGIC %restart_python

# COMMAND ----------
dbutils.widgets.text("schema", "skywatch.stream")
dbutils.widgets.text("champion_model", "skywatch.ml.eta_touchdown")
dbutils.widgets.text("results_table", "skywatch.ml.weather_prod_folds")
dbutils.widgets.text("seeds", "1,2,3")
SCHEMA = dbutils.widgets.get("schema")
CHAMPION_MODEL = dbutils.widgets.get("champion_model")
RESULTS = dbutils.widgets.get("results_table")
SEEDS = [int(s) for s in dbutils.widgets.get("seeds").split(",")]

# COMMAND ----------
# MAGIC %run ./eta_features

# COMMAND ----------
import lightgbm as lgb
import mlflow
import numpy as np
import pandas as pd
from pyspark.sql import functions as F

from lib.weather import SKY_FEATURES, add_weather_features, make_day_folds, prod_verdict
from wx_days import PROD_DAYS

TARGET = ETA_TARGET
FEATURES = {"B": list(ETA_FEATURES), "S": list(ETA_FEATURES) + SKY_FEATURES}

confirmed = (spark.table(f"{SCHEMA}.gold_touchdowns").where(F.col("touchdown_confidence") == "confirmed")
             .select("seg_id"))
sdf = add_eta_features(
    spark.table(f"{SCHEMA}.gold_arrival_tracks").join(confirmed, "seg_id")
    .where(F.col(TARGET).between(0.5, 40))
    .where(F.col("dist_to_apt_nm").isNotNull() & F.col("alt_ft").isNotNull())
    .where(F.col("gs_kt") > 60)
    .withColumn("obs_date", F.date_format("snapshot_ts", "yyyy-MM-dd"))
    .where(F.col("obs_date").isin(PROD_DAYS))
)
pdf = eta_pandas(
    sdf.withColumn("baseline_pred", F.col("dist_to_apt_nm") / F.col("gs_kt") * 60)
    .select("seg_id", "obs_date", "snapshot_ts", TARGET, "baseline_pred", *ETA_FEATURES).toPandas())
pdf = add_weather_features(pdf, spark.table(f"{SCHEMA}.silver_metar").toPandas())
per_day = pdf.groupby("obs_date").size()
print(f"{len(pdf):,} rows | {per_day.size} days | min rows/day {per_day.min():,} | "
      f"weather coverage {pdf.wx_vis_sm.notna().mean():.1%}")
if per_day.size != len(PROD_DAYS):
    dbutils.notebook.exit(f"NOT READY: {len(PROD_DAYS) - per_day.size} listed days have no rows")

# COMMAND ----------
mlflow.set_registry_uri("databricks-uc")
champion = mlflow.lightgbm.load_model(f"models:/{CHAMPION_MODEL}@champion")
params = {k: v for k, v in champion.get_params().items() if v is not None}

folds = make_day_folds(PROD_DAYS, 5)
TOTAL = len(folds) * len(FEATURES) * len(SEEDS)
data_rows = int(len(pdf))
done = set()
if spark.catalog.tableExists(RESULTS):
    prior = spark.table(RESULTS).select("fold", "arm", "seed", "data_rows").distinct().toPandas()
    assert set(prior.data_rows) <= {data_rows}, "the data changed since the first fit: drop the results table to start again"
    done = {(int(r.fold), r.arm, int(r.seed)) for r in prior.itertuples()}
todo = [(k, arm, seed) for k in range(len(folds)) for arm in FEATURES for seed in SEEDS if (k, arm, seed) not in done]
print(f"checkpoint: {len(done)}/{TOTAL} fits done")

for k, arm, seed in todo:
    held, feats = folds[k], FEATURES[arm]
    train = pdf[~pdf.obs_date.isin(held)]
    model = lgb.LGBMRegressor(**{**params, "random_state": seed, "n_jobs": -1, "verbose": -1})
    model.fit(train[feats], train[TARGET], categorical_feature=[feats.index(c) for c in ETA_CAT])
    rows = []
    for day in held:
        d = pdf[pdf.obs_date == day]
        err = np.abs(model.predict(d[feats]) - d[TARGET].to_numpy())
        rows.append({"fold": k, "day": day, "arm": arm, "seed": seed, "n": int(len(d)), "mae": float(err.mean()),
                     "data_rows": data_rows})
    spark.createDataFrame(pd.DataFrame(rows)).write.mode("append").saveAsTable(RESULTS)      # the checkpoint
    done.add((k, arm, seed))
    print(f"saved fold {k} arm {arm} seed {seed}  ({len(done)}/{TOTAL})", flush=True)

# COMMAND ----------
res = spark.table(RESULTS).toPandas()
day = res.groupby(["day", "arm"])["mae"].mean().unstack("arm")
gain = (day["B"] - day["S"]) / day["B"]
display(pd.DataFrame({"B": day["B"], "S": day["S"], "gain": gain}).reset_index().round(4))
passed, text = prod_verdict(gain.tolist())
summary = f"{'CONFIRMED' if passed else 'NOT CONFIRMED'} | {text}"
print(summary)
dbutils.notebook.exit(summary)
