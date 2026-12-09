# Databricks notebook source
# MAGIC %md
# MAGIC # Weather experiment 2 — leave-days-out over 20 fog and 20 clear days
# MAGIC
# MAGIC Design and pass rule: `docs/WEATHER_PLAN.md` ("Experiment 2"), written before any model was
# MAGIC fit. B = the 18 current features; C = B + 4 physical weather features. 5 folds, 3 seeds, no
# MAGIC tuning (the champion's hyper-parameters). Reads only `skywatch.wxtest`; changes no model alias.
# MAGIC
# MAGIC **Checkpointed:** every fit (fold, arm, seed) is appended to the results table as soon as it
# MAGIC ends. A run does the next `folds_per_run` unfinished folds and skips finished fits, so a quota
# MAGIC stop loses at most one fit. When all 30 are in, it prints the verdict and pauses its schedule.

# COMMAND ----------
# MAGIC %pip install -q lightgbm
# MAGIC %restart_python

# COMMAND ----------
dbutils.widgets.text("schema", "skywatch.wxtest")
dbutils.widgets.text("champion_model", "skywatch.ml.eta_touchdown")
dbutils.widgets.text("results_table", "skywatch.ml.weather_folds")
dbutils.widgets.text("seeds", "1,2,3")
dbutils.widgets.text("folds_per_run", "1")
dbutils.widgets.text("job_id", "")
SCHEMA = dbutils.widgets.get("schema")
CHAMPION_MODEL = dbutils.widgets.get("champion_model")
RESULTS = dbutils.widgets.get("results_table")
SEEDS = [int(s) for s in dbutils.widgets.get("seeds").split(",")]
FOLDS_PER_RUN = int(dbutils.widgets.get("folds_per_run"))
JOB_ID = dbutils.widgets.get("job_id").strip()

# COMMAND ----------
# MAGIC %run ./eta_features

# COMMAND ----------
import lightgbm as lgb
import mlflow
import numpy as np
import pandas as pd
from pyspark.sql import functions as F

from lib.weather import PHYSICAL_FEATURES, SKY_FEATURES, WIND_FEATURES, add_weather_features, fog_verdict, make_folds
from wx_days import DAY_PAIRS

TARGET = ETA_TARGET
FEATURES = {"B": list(ETA_FEATURES), "C": list(ETA_FEATURES) + PHYSICAL_FEATURES}
# experiment 3 (docs/WEATHER_PLAN.md): what carries the gain? W wind, S sky, F signed flow, E era (no weather)
FEATURES.update({"W": list(ETA_FEATURES) + WIND_FEATURES, "S": list(ETA_FEATURES) + SKY_FEATURES,
                 "F": list(ETA_FEATURES) + ["wx_flow_kt"], "E": list(ETA_FEATURES) + ["era_day"],
                 "Q": list(ETA_FEATURES) + ["doy_sin", "doy_cos"]})   # Q: season, no weather
days = sorted([*DAY_PAIRS, *DAY_PAIRS.values()])

if not spark.catalog.tableExists(f"{SCHEMA}.gold_arrival_tracks"):
    dbutils.notebook.exit("NOT READY: the test Gold tables are not built yet")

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
_doy = pd.to_datetime(pdf.obs_date).dt.dayofyear.to_numpy() / 365.25 * 2 * np.pi
pdf["doy_sin"], pdf["doy_cos"] = np.sin(_doy), np.cos(_doy)
pdf["era_day"] = (pd.to_datetime(pdf.obs_date) - pd.Timestamp("2024-01-01")).dt.days.astype("float64")

per_day = pdf.groupby("obs_date").size()
missing = [d for d in days if per_day.get(d, 0) < 3000]   # floor lowered from 5,000 before any fit (2024-03-27: 3,413 rows)
print(f"{len(pdf):,} rows | {per_day.size} days | weather coverage {pdf.wx_vis_sm.notna().mean():.1%} | "
      f"thin or missing days: {missing}")
if missing:
    dbutils.notebook.exit(f"NOT READY: {len(missing)} listed days missing or nearly empty — nothing was fitted")

# COMMAND ----------
mlflow.set_registry_uri("databricks-uc")
champion = mlflow.lightgbm.load_model(f"models:/{CHAMPION_MODEL}@champion")
params = {k: v for k, v in champion.get_params().items() if v is not None}
print("fixed parameters (champion):", {k: params[k] for k in ("n_estimators", "num_leaves", "learning_rate",
                                                              "feature_fraction") if k in params})

# COMMAND ----------
folds = make_folds(list(DAY_PAIRS), DAY_PAIRS)
fog_days = set(DAY_PAIRS)
TOTAL = len(folds) * len(FEATURES) * len(SEEDS)
data_rows = int(len(pdf))

done = set()
if spark.catalog.tableExists(RESULTS):
    prior = spark.table(RESULTS).select("fold", "arm", "seed", "data_rows").distinct().toPandas()
    # a checkpoint is only valid for the same data: never mix fits from two different builds
    assert set(prior.data_rows) <= {data_rows}, (f"{RESULTS} was written for {set(prior.data_rows)} rows, now {data_rows}: "
                                                 "the data changed — drop the table to start again")
    done = {(int(r.fold), r.arm, int(r.seed)) for r in prior.itertuples()}
todo = [(k, arm, seed) for k in range(len(folds)) for arm in FEATURES for seed in SEEDS if (k, arm, seed) not in done]
this_run = sorted({k for k, _, _ in todo})[:FOLDS_PER_RUN]
print(f"checkpoint: {len(done)}/{TOTAL} fits done | this run: folds {this_run}")

for k, arm, seed in [t for t in todo if t[0] in this_run]:
    held, feats = folds[k], FEATURES[arm]
    train = pdf[~pdf.obs_date.isin(held)]
    model = lgb.LGBMRegressor(**{**params, "random_state": seed, "n_jobs": -1, "verbose": -1})
    model.fit(train[feats], train[TARGET], categorical_feature=[feats.index(c) for c in ETA_CAT])
    rows = []
    for day in held:
        d = pdf[pdf.obs_date == day]
        err = np.abs(model.predict(d[feats]) - d[TARGET].to_numpy())
        ifr_mask = ((d.wx_vis_sm < 3) | (d.wx_ceiling_ft < 1000)).to_numpy()
        rows.append({"fold": k, "day": day, "kind": "fog" if day in fog_days else "clear", "arm": arm,
                     "seed": seed, "n": int(len(d)), "mae": float(err.mean()), "n_ifr": int(ifr_mask.sum()),
                     "mae_ifr": float(err[ifr_mask].mean()) if ifr_mask.any() else float("nan"),
                     "data_rows": data_rows})
    spark.createDataFrame(pd.DataFrame(rows)).write.mode("append").saveAsTable(RESULTS)     # the checkpoint
    done.add((k, arm, seed))
    print(f"saved fold {k} arm {arm} seed {seed}  ({len(done)}/{TOTAL})", flush=True)

if len(done) < TOTAL:
    dbutils.notebook.exit(f"CHECKPOINT {len(done)}/{TOTAL} fits done; the next run continues")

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

# experiment 3: share of C's gain carried by each arm (reading rules in docs/WEATHER_PLAN.md)
mae = res.groupby(["day", "kind", "arm"])["mae"].mean().unstack("arm")
gains = {arm: ((mae["B"] - mae[arm]) / mae["B"]) for arm in mae.columns if arm != "B"}
if "W" in gains:
    cg = gains["C"].mean()
    for arm in ["C", "W", "S", "F", "E", "Q"]:
        g = gains[arm]
        print(f"arm {arm}: gain all {g.mean():+.1%} (share of C {g.mean() / cg:.0%}) | fog {g.xs('fog', level='kind').mean():+.1%}"
              f" | clear {g.xs('clear', level='kind').mean():+.1%}")

# all done: stop the daily schedule so no more quota is used
if JOB_ID:
    from databricks.sdk import WorkspaceClient
    from databricks.sdk.service.jobs import CronSchedule, JobSettings, PauseStatus
    w = WorkspaceClient()
    sch = w.jobs.get(int(JOB_ID)).settings.schedule
    if sch:
        w.jobs.update(int(JOB_ID), new_settings=JobSettings(schedule=CronSchedule(
            quartz_cron_expression=sch.quartz_cron_expression, timezone_id=sch.timezone_id,
            pause_status=PauseStatus.PAUSED)))
        print("daily schedule paused")
dbutils.notebook.exit(summary)
