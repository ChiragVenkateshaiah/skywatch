# Databricks notebook source
# MAGIC %md
# MAGIC # One-off: create `gold_day_quality` without rebuilding the gold layer (docs/DATA_SCALEUP_PLAN.md, backlog B6)
# MAGIC
# MAGIC `src/build_gold.py` in `full` mode writes `gold_day_quality`, but `full` mode also rebuilds **every** gold table from all of history,
# MAGIC including the model training tables. This notebook computes only the day-quality table from the gold tables that already exist
# MAGIC (`gold_arrival_tracks`, `gold_touchdowns`), using the same tested helper (`lib.dq.day_quality_dataframe`: usable day = at least
# MAGIC 16,500 training rows and at least 95 % confirmed touchdowns; thresholds live in `lib/dq.py` only).
# MAGIC **Prints only, unless the widget `write` is `true`**; then it does `CREATE OR REPLACE TABLE <schema>.gold_day_quality` and nothing else.
# MAGIC It changes no other table, model, job or alias. Informational: nothing reads this table yet.

# COMMAND ----------
dbutils.widgets.text("stream_schema", "skywatch.stream")
dbutils.widgets.text("min_touchdowns", "20")        # a day needs this many touchdowns to count (same cut as gold_demand_15m)
dbutils.widgets.dropdown("write", "false", ["false", "true"])
S = dbutils.widgets.get("stream_schema")
MIN_TD = int(dbutils.widgets.get("min_touchdowns"))
WRITE = dbutils.widgets.get("write") == "true"
TBLPROPS = "delta.autoOptimize.optimizeWrite = true, delta.autoOptimize.autoCompact = true"   # same as build_gold.py

# COMMAND ----------
from lib import dq

sdf = dq.day_quality_dataframe(spark, S, MIN_TD)
sdf.createOrReplaceTempView("_gold_day_quality_src")
n_days = sdf.count()
n_usable = sdf.where("usable").count()
print(f"{n_days} days, {n_usable} usable, {n_days - n_usable} thin")
display(sdf.where("NOT usable").orderBy("day"))
display(sdf.orderBy("day"))

# COMMAND ----------
if WRITE:
    spark.sql(f"""
CREATE OR REPLACE TABLE {S}.gold_day_quality
TBLPROPERTIES ({TBLPROPS}) AS
SELECT * FROM _gold_day_quality_src
""")
    print(f"wrote {S}.gold_day_quality: {spark.table(f'{S}.gold_day_quality').count()} rows")
else:
    print("write = false: nothing written. Review the numbers, then rerun with write = true.")
dbutils.notebook.exit(f"days={n_days} usable={n_usable} thin={n_days - n_usable} written={WRITE}")
