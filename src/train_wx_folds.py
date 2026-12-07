# Databricks notebook source
# MAGIC %md
# MAGIC # Weather experiment 2 — leave-days-out over 20 fog and 20 clear days
# MAGIC
# MAGIC Design and pass rule: `docs/WEATHER_PLAN.md` ("Experiment 2"), written before any model was
# MAGIC fit. B = the 18 current features; C = B + 4 physical weather features. 5 folds, 3 seeds, no
# MAGIC tuning (the champion's hyper-parameters). Reads only `skywatch.wxtest`; changes no model alias.

# COMMAND ----------
# MAGIC %pip install -q lightgbm
# MAGIC %restart_python

# COMMAND ----------
dbutils.widgets.text("schema", "skywatch.wxtest")
dbutils.widgets.text("champion_model", "skywatch.ml.eta_touchdown")
dbutils.widgets.text("results_table", "skywatch.ml.weather_folds")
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
from sklearn.metrics import mean_absolute_error

from lib.weather import PHYSICAL_FEATURES, add_weather_features, fog_verdict, make_folds
from wx_days import DAY_PAIRS

TARGET = ETA_TARGET
FEATURES = {"B": list(ETA_FEATURES), "C": list(ETA_FEATURES) + PHYSICAL_FEATURES}
days = sorted([*DAY_PAIRS, *DAY_PAIRS.values()])

confirmed = (spark.table(f"{SCHEMA}.gold_touchdowns").where(F.col("touchdown_confidence") == "confirmed")
             .select("seg_id"))
sdf = add_eta_features(
    spark.table(f"{SCHEMA}.gold_arrival_tracks").join(confirmed, "seg_id")
    .where(F.col(TARGET).between(0.5, 40))
    .where(F.col("dist_to_apt_nm").isNotNull() & F.col("alt_ft").isNotNull())
    .where(F.col("gs_kt") > 60)
    .withColumn("obs_date", F.date_format("snapshot_ts", "yyyy-MM-dd"))
    .where(F.col("obs_date").isin(days))
).withColumn("baseline_pred", F.col("dist_to_apt_nm") / F.col("gs_kt") * 60)
pdf = eta_pandas(sdf.select("seg_id", "obs_date", "snapshot_ts", TARGET, "baseline_pred", *ETA_FEATURES).toPandas())
pdf = add_weather_features(pdf, spark.table(f"{SCHEMA}.silver_metar").toPandas())

per_day = pdf.groupby("obs_date").size()
missing = [d for d in days if per_day.get(d, 0) < 5000]
print(f"{len(pdf):,} rows | {per_day.size} days | weather coverage {pdf.wx_vis_sm.notna().mean():.1%} | "
      f"thin or missing days: {missing}")
assert len(missing) == 0, "a listed day is missing or nearly empty — fix the data before fitting anything"

# COMMAND ----------
mlflow.set_registry_uri("databricks-uc")
champion = mlflow.lightgbm.load_model(f"models:/{CHAMPION_MODEL}@champion")
params = {k: v for k, v in champion.get_params().items() if v is not None}
print("fixed parameters (champion):", {k: params[k] for k in ("n_estimators", "num_leaves", "learning_rate",
                                                              "feature_fraction") if k in params})

# COMMAND ----------
folds = make_folds(list(DAY_PAIRS), DAY_PAIRS)
fog_days = set(DAY_PAIRS)
spark.sql(f"DROP TABLE IF EXISTS {RESULTS}")
for k, held in enumerate(folds):
    train = pdf[~pdf.obs_date.isin(held)]
    rows = []
    for arm, feats in FEATURES.items():
        for seed in SEEDS:
            model = lgb.LGBMRegressor(**{**params, "random_state": seed, "n_jobs": -1, "verbose": -1})
            model.fit(train[feats], train[TARGET], categorical_feature=[feats.index(c) for c in ETA_CAT])
            for day in held:
                d = pdf[pdf.obs_date == day]
                err = np.abs(model.predict(d[feats]) - d[TARGET].to_numpy())
                ifr_mask = ((d.wx_vis_sm < 3) | (d.wx_ceiling_ft < 1000)).to_numpy()
                rows.append({"fold": k, "day": day, "kind": "fog" if day in fog_days else "clear", "arm": arm,
                             "seed": seed, "n": int(len(d)), "mae": float(err.mean()),
                             "n_ifr": int(ifr_mask.sum()),
                             "mae_ifr": float(err[ifr_mask].mean()) if ifr_mask.any() else None})
            print(f"fold {k} arm {arm} seed {seed} done", flush=True)
    # saved fold by fold, so a stopped run keeps what it has
    spark.createDataFrame(pd.DataFrame(rows)).write.mode("append").option("mergeSchema", "true").saveAsTable(RESULTS)

# COMMAND ----------
res = spark.table(RESULTS).toPandas()
day = res.groupby(["day", "kind", "arm"])[["mae", "mae_ifr"]].mean().unstack("arm")
gain = (day[("mae", "B")] - day[("mae", "C")]) / day[("mae", "B")]
display(pd.DataFrame({"B": day[("mae", "B")], "C": day[("mae", "C")], "gain": gain}).reset_index().round(4))
fog_g = gain.xs("fog", level="kind").tolist()
clear_g = gain.xs("clear", level="kind").tolist()
passed, text = fog_verdict(fog_g, clear_g)
seed_sd = res[res.arm == "B"].groupby("day")["mae"].std() / res[res.arm == "B"].groupby("day")["mae"].mean()
ifr = res[res.kind == "fog"].groupby("arm")["mae_ifr"].mean()
summary = (f"{'CONFIRMED' if passed else 'NOT CONFIRMED'} | {text} | seed noise (B) {seed_sd.mean():.1%} | "
           f"IFR rows only: B {ifr['B']:.3f} -> C {ifr['C']:.3f}")
print(summary)
dbutils.notebook.exit(summary)
