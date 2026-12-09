# Databricks notebook source
# MAGIC %md
# MAGIC # SkyWatch — Arc 1: does weather help Model 1? (docs/WEATHER_PLAN.md)
# MAGIC
# MAGIC A controlled three-way comparison on the **same held-out days**:
# MAGIC
# MAGIC | Arm | Model | Features |
# MAGIC |---|---|---|
# MAGIC | A | `@champion` of `eta_touchdown` (as deployed) | 18 |
# MAGIC | B | retrained on the current Gold, no weather | 18 |
# MAGIC | C | retrained on the current Gold, with weather | 18 + 8 |
# MAGIC
# MAGIC B and C share the split, the Hyperopt space, the seed and the budget (`max_evals`), so the
# MAGIC only difference is the weather features. Decision rules were written before the results
# MAGIC (plan §6): the weather effect is C vs **B**, judged with the promotion gate's own noise band.
# MAGIC
# MAGIC Held-out: `test_date` (the windy day) plus `extra_test_dates` (a clear day), reported
# MAGIC separately. Validation = the latest day with at least 500 rows (the stub rows at the end of a
# MAGIC month are not a day). Nothing here flips `@champion`: a weather model also needs a live
# MAGIC weather feed (plan step 5) before it could serve.

# COMMAND ----------
# MAGIC %pip install -q lightgbm hyperopt
# MAGIC %restart_python

# COMMAND ----------
try:
    dbutils.widgets.text("stream_schema", "skywatch.stream")
    dbutils.widgets.text("champion_model", "skywatch.ml.eta_touchdown")
    dbutils.widgets.text("wx_model", "skywatch.ml.eta_touchdown_wx")
    dbutils.widgets.text("test_date", "2026-11-01")
    dbutils.widgets.text("extra_test_dates", "2026-12-01")
    dbutils.widgets.text("max_evals", "24")
    dbutils.widgets.text("ablation_table", "weather_ablation")
    dbutils.widgets.text("register_model", "true")
    STREAM = dbutils.widgets.get("stream_schema")
    CHAMPION_MODEL = dbutils.widgets.get("champion_model")
    WX_MODEL = dbutils.widgets.get("wx_model")
    TEST_DATE = dbutils.widgets.get("test_date")
    EXTRA_DATES = [d.strip() for d in dbutils.widgets.get("extra_test_dates").split(",") if d.strip()]
    MAX_EVALS = int(dbutils.widgets.get("max_evals"))
    ABLATION_TABLE = dbutils.widgets.get("ablation_table")
    REGISTER = dbutils.widgets.get("register_model").lower() == "true"
except Exception:
    STREAM, CHAMPION_MODEL, WX_MODEL = "skywatch.stream", "skywatch.ml.eta_touchdown", "skywatch.ml.eta_touchdown_wx"
    TEST_DATE, EXTRA_DATES, MAX_EVALS = "2026-11-01", ["2026-12-01"], 24
    ABLATION_TABLE, REGISTER = "weather_ablation", True
CATALOG = STREAM.split(".")[0]
print(f"{STREAM} | test {TEST_DATE} + {EXTRA_DATES} | budget {MAX_EVALS} trials per arm")

# COMMAND ----------
# MAGIC %run ./eta_features

# COMMAND ----------
# MAGIC %md ## 1. Load (same filters as `train_eta.py`) and join the weather

# COMMAND ----------
import numpy as np
import pandas as pd
from pyspark.sql import functions as F

from lib.weather import WX_FEATURES, add_weather_features

TARGET = ETA_TARGET
FEATURES_B = list(ETA_FEATURES)
FEATURES_C = FEATURES_B + WX_FEATURES

confirmed = (spark.table(f"{STREAM}.gold_touchdowns").where(F.col("touchdown_confidence") == "confirmed")
             .select("seg_id"))
sdf = add_eta_features(
    spark.table(f"{STREAM}.gold_arrival_tracks").join(confirmed, "seg_id")
    .where(F.col(TARGET).between(0.5, 40))
    .where(F.col("dist_to_apt_nm").isNotNull() & F.col("alt_ft").isNotNull())
    .where(F.col("gs_kt") > 60)
    .withColumn("obs_date", F.to_date("snapshot_ts"))
).withColumn("baseline_pred", F.col("dist_to_apt_nm") / F.col("gs_kt") * 60)

pdf = eta_pandas(sdf.select("seg_id", "obs_date", "snapshot_ts", "ac_type", TARGET, "baseline_pred",
                            *FEATURES_B).toPandas())
metar = spark.table(f"{STREAM}.silver_metar").toPandas()
pdf = add_weather_features(pdf, metar)
cover = pdf["wx_wind_kt"].notna().mean()
print(f"{len(pdf):,} rows | {pdf.seg_id.nunique():,} arrivals | {pdf.obs_date.nunique()} days | "
      f"weather coverage {cover:.1%} | METAR reports {len(metar)}")

# COMMAND ----------
# MAGIC %md ## 2. Split (identical for B and C)

# COMMAND ----------
test_days = [pd.Timestamp(d).date() for d in [TEST_DATE, *EXTRA_DATES]]
held = pdf.obs_date.isin(test_days)
pool = pdf[~held]
day_rows = pool.groupby("obs_date").size()
val_day = max(d for d, n in day_rows.items() if n >= 500)
train = pool[pool.obs_date != val_day]
val = pool[pool.obs_date == val_day]
tests = {str(d): pdf[pdf.obs_date == d] for d in test_days}
for name, d in [("train", train), ("val", val), *[(f"test {k}", v) for k, v in tests.items()]]:
    print(f"{name:16} {len(d):>7,} rows {d.seg_id.nunique():>5} arrivals "
          f"weather coverage {d['wx_wind_kt'].notna().mean():.0%}")
print(f"validation day: {val_day}")

# COMMAND ----------
# MAGIC %md ## 3. One arm = Hyperopt + refit on train+val (the same recipe as `train_eta.py`)

# COMMAND ----------
import lightgbm as lgb
import mlflow
from hyperopt import STATUS_OK, Trials, fmin, hp, tpe
from sklearn.metrics import mean_absolute_error

mlflow.set_registry_uri("databricks-uc")
space = {
    "num_leaves": hp.quniform("num_leaves", 15, 255, 1),
    "learning_rate": hp.loguniform("learning_rate", np.log(0.01), np.log(0.3)),
    "feature_fraction": hp.uniform("feature_fraction", 0.5, 1.0),
    "bagging_fraction": hp.uniform("bagging_fraction", 0.5, 1.0),
    "min_child_samples": hp.quniform("min_child_samples", 10, 200, 5),
    "lambda_l2": hp.loguniform("lambda_l2", np.log(1e-3), np.log(10.0)),
}


def run_arm(arm, feats):
    cat_idx = [feats.index(c) for c in ETA_CAT]
    X_tr, y_tr, X_va, y_va = train[feats], train[TARGET], val[feats], val[TARGET]

    def objective(p):
        p = {**p, "num_leaves": int(p["num_leaves"]), "min_child_samples": int(p["min_child_samples"]),
             "objective": "mae", "n_estimators": 2000, "n_jobs": -1, "verbose": -1}
        with mlflow.start_run(nested=True):
            m = lgb.LGBMRegressor(**p)
            m.fit(X_tr, y_tr, eval_set=[(X_va, y_va)], eval_metric="mae", categorical_feature=cat_idx,
                  callbacks=[lgb.early_stopping(50, verbose=False)])
            mae = mean_absolute_error(y_va, m.predict(X_va))
            mlflow.log_metric("val_mae", mae)
            return {"loss": mae, "status": STATUS_OK}

    with mlflow.start_run(run_name=f"weather_arm_{arm}") as run:
        mlflow.log_params({"arm": arm, "n_features": len(feats), "val_day": str(val_day),
                           "test_date": TEST_DATE, "max_evals": MAX_EVALS})
        best = fmin(objective, space, algo=tpe.suggest, max_evals=MAX_EVALS, trials=Trials(),
                    rstate=np.random.default_rng(42))
        bp = {"num_leaves": int(best["num_leaves"]), "learning_rate": float(best["learning_rate"]),
              "feature_fraction": float(best["feature_fraction"]), "bagging_fraction": float(best["bagging_fraction"]),
              "min_child_samples": int(best["min_child_samples"]), "lambda_l2": float(best["lambda_l2"]),
              "objective": "mae", "n_jobs": -1, "verbose": -1}
        probe = lgb.LGBMRegressor(**bp, n_estimators=2000)
        probe.fit(X_tr, y_tr, eval_set=[(X_va, y_va)], eval_metric="mae", categorical_feature=cat_idx,
                  callbacks=[lgb.early_stopping(50, verbose=False)])
        n_final = max(50, round((probe.best_iteration_ or 2000) * 1.15))
        model = lgb.LGBMRegressor(**bp, n_estimators=n_final)
        model.fit(pd.concat([X_tr, X_va]), pd.concat([y_tr, y_va]), categorical_feature=cat_idx)
        mlflow.log_params(bp)
        mlflow.log_metric("n_estimators_final", n_final)
        return model, run.info.run_id


model_b, run_b = run_arm("B_no_weather", FEATURES_B)
model_c, run_c = run_arm("C_weather", FEATURES_C)

# COMMAND ----------
# MAGIC %md ## 4. Score A (champion), B, C and the baseline on each held-out day, by distance band

# COMMAND ----------
from mlflow import MlflowClient

client = MlflowClient()
champ_mv = client.get_model_version_by_alias(CHAMPION_MODEL, "champion")
assert (champ_mv.tags or {}).get("model_flavor", "lightgbm") == "lightgbm", "champion is not a LightGBM model"
model_a = mlflow.lightgbm.load_model(f"models:/{CHAMPION_MODEL}@champion")
print(f"A = {CHAMPION_MODEL} v{champ_mv.version}")


def by_band(df, pred):
    b = pd.cut(df["dist_to_apt_nm"], [0, 20, 40, 70, 101], include_lowest=True,
               labels=["0-20nm", "20-40nm", "40-70nm", "70-100nm"])
    out = {str(k): mean_absolute_error(df[TARGET][b == k], pred[(b == k).to_numpy()])
           for k in b.cat.categories if (b == k).sum()}
    out["ALL"] = mean_absolute_error(df[TARGET], pred)
    return out


rows, bands = [], {}
for day, d in tests.items():
    preds = {"A_champion": model_a.predict(d[FEATURES_B]), "B_no_weather": model_b.predict(d[FEATURES_B]),
             "C_weather": model_c.predict(d[FEATURES_C]), "baseline": d["baseline_pred"].to_numpy()}
    for arm, p in preds.items():
        bands[(day, arm)] = by_band(d, p)
        for band, mae in bands[(day, arm)].items():
            rows.append({"test_day": day, "arm": arm, "band": band, "mae_min": round(float(mae), 4),
                         "n": int(len(d)) if band == "ALL" else int(((pd.cut(d["dist_to_apt_nm"], [0, 20, 40, 70, 101], include_lowest=True,
                                      labels=["0-20nm", "20-40nm", "40-70nm", "70-100nm"])) == band).sum())})
ablation = pd.DataFrame(rows)
display(ablation.pivot_table(index=["test_day", "band"], columns="arm", values="mae_min").round(3))
spark.createDataFrame(ablation).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(
    f"{CATALOG}.ml.{ABLATION_TABLE}")

with mlflow.start_run(run_id=run_c):
    for (day, arm), bd in bands.items():
        mlflow.log_metric(f"test_mae_{day}_{arm}", bd["ALL"])

# COMMAND ----------
# MAGIC %md ## 5. The decision rules (plan §6) — C vs B is the weather effect; C vs A goes through the gate maths

# COMMAND ----------
from lib.promotion import evaluate_gate

verdicts = {}
for day in tests:
    c_vs_b = evaluate_gate(bands[(day, "C_weather")], bands[(day, "B_no_weather")], 2.0, 1.0, 0.15)
    c_vs_a = evaluate_gate(bands[(day, "C_weather")], bands[(day, "A_champion")], 2.0, 1.0, 0.15)
    b_vs_a = evaluate_gate(bands[(day, "B_no_weather")], bands[(day, "A_champion")], 2.0, 1.0, 0.15)
    gain_b = 100 * (bands[(day, "B_no_weather")]["ALL"] - bands[(day, "C_weather")]["ALL"]) / bands[(day, "B_no_weather")]["ALL"]
    verdicts[day] = {"C_vs_B_gain_pct": round(gain_b, 2), "C_vs_B": c_vs_b.passed, "C_vs_A": c_vs_a.passed, "B_vs_A": b_vs_a.passed}
    print(f"\n=== {day} ===")
    print(f"  weather effect (C vs B): MAE {bands[(day, 'B_no_weather')]['ALL']:.3f} -> "
          f"{bands[(day, 'C_weather')]['ALL']:.3f}  ({gain_b:+.1f}% better; the gate's claim bar is 2%)")
    for name, g in [("C vs B", c_vs_b), ("C vs A (champion)", c_vs_a), ("B vs A (data effect)", b_vs_a)]:
        print(f"  {name}: {'PASS' if g.passed else 'HOLD'}  " + " | ".join(g.reasons))
print("\nweather features used by C, by gain:")
imp = pd.DataFrame({"feature": FEATURES_C, "gain": model_c.booster_.feature_importance("gain")})
display(imp[imp.feature.isin(WX_FEATURES)].sort_values("gain", ascending=False))

# COMMAND ----------
# MAGIC %md ## 6. Register C (for plan step 5) — never as `eta_touchdown@champion`

# COMMAND ----------
if REGISTER:
    model_uri = f"runs:/{run_c}/model"
    with mlflow.start_run(run_id=run_c):
        from mlflow.models import infer_signature
        mlflow.lightgbm.log_model(model_c, "model", signature=infer_signature(tests[TEST_DATE][FEATURES_C],
                                  model_c.predict(tests[TEST_DATE][FEATURES_C])),
                                  input_example=tests[TEST_DATE][FEATURES_C].head(3))
    mv = mlflow.register_model(model_uri, WX_MODEL)
    client.set_registered_model_alias(WX_MODEL, "challenger", mv.version)
    client.set_model_version_tag(WX_MODEL, mv.version, "uses_weather", "true")
    client.set_model_version_tag(WX_MODEL, mv.version, "test_date", TEST_DATE)
    client.set_model_version_tag(WX_MODEL, mv.version, "c_vs_b_gain_pct", str(verdicts[TEST_DATE]["C_vs_B_gain_pct"]))
    print(f"registered {WX_MODEL} v{mv.version} as @challenger (needs the live weather path before it can serve)")
else:
    print("register_model=false: a robustness check, nothing registered")
