# Databricks notebook source
# MAGIC %md
# MAGIC # Publish the model card (docs/APP_REDESIGN_PLAN.md, stage 2)
# MAGIC
# MAGIC The App cannot read the model registry, so this reads the `champion` and `challenger` versions of Model 1 and writes one row each to
# MAGIC `<catalog>.ml.model_card` (replaced every run: it is a snapshot, not a history; the history is `promotion_audit`).
# MAGIC Every number is a registry tag; a missing tag is NULL, shown as "not recorded". It changes no model, alias or prediction table.
# MAGIC Writes only when `write` is `true`; otherwise it prints the rows.

# COMMAND ----------
dbutils.widgets.text("stream_schema", "skywatch.stream")
dbutils.widgets.text("model_name", "skywatch.ml.eta_touchdown")
dbutils.widgets.dropdown("write", "false", ["false", "true"])
STREAM, MODEL_NAME = dbutils.widgets.get("stream_schema"), dbutils.widgets.get("model_name")
WRITE = dbutils.widgets.get("write") == "true"
CATALOG = STREAM.split(".")[0]
TABLE = f"{CATALOG}.ml.model_card"

# COMMAND ----------
import datetime as dt

import mlflow
import pandas as pd
from mlflow import MlflowClient

from lib import model_card as mc

mlflow.set_registry_uri("databricks-uc")
client, now, rows = MlflowClient(), dt.datetime.now(dt.timezone.utc).replace(tzinfo=None), []
for alias in mc.ALIASES:
    try:
        mv = client.get_model_version_by_alias(MODEL_NAME, alias)
    except Exception as exc:  # noqa: BLE001 - the alias may not exist (no challenger waiting): that is a normal state
        print(f"{alias}: not set ({type(exc).__name__})")
        continue
    rows.append(mc.card_row(alias, mv.version, dict(mv.tags or {}), mv.creation_timestamp, now, MODEL_NAME))
pdf = pd.DataFrame(rows, columns=mc.COLUMNS)
print(pdf.to_string(index=False))

# COMMAND ----------
if not WRITE:
    dbutils.notebook.exit(f"print-only: {len(pdf)} row(s); nothing written")
if pdf.empty:
    dbutils.notebook.exit("no aliases found; nothing written")
spark.createDataFrame(pdf.astype(object).where(pdf.notna(), None)).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(TABLE)
dbutils.notebook.exit(f"wrote {len(pdf)} row(s) to {TABLE}")
