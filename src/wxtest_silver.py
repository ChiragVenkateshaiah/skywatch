# Databricks notebook source
# MAGIC %md
# MAGIC # Test load: another ADS-B source into a **separate** schema (docs/WEATHER_PLAN.md)
# MAGIC
# MAGIC Runs the real `pipeline_medallion.py` Bronze and Silver functions as a one-off **batch** job on
# MAGIC a test Volume, and writes `<schema>.silver_positions`. A stand-in for `dlt` records the two
# MAGIC functions and a stand-in for `spark.readStream` reads the files in batch, so the transforms are
# MAGIC the production code, not a copy. Nothing in `skywatch.stream` is read or written.
# MAGIC (Free Edition allows one pipeline per type, so a second pipeline is not an option.)

# COMMAND ----------
import os
import sys
import types

dbutils.widgets.text("schema", "skywatch.wxtest")
dbutils.widgets.text("landing", "/Volumes/skywatch/wxtest/landing")
SCHEMA = dbutils.widgets.get("schema")
LANDING = dbutils.widgets.get("landing")
assert not SCHEMA.endswith(".stream"), "this test notebook must never write to the production schema"

tables = {}


class _Reader:
    def __init__(self, session):
        self.session, self.opts = session, {}

    def format(self, _):
        return self

    def option(self, k, v):
        if not k.startswith("cloudFiles."):
            self.opts[k] = v
        return self

    def load(self, path):
        return self.session.read.options(**self.opts).option("recursiveFileLookup", "true").json(path)

    def table(self, name):
        return tables[name]()


class _Spark:
    def __init__(self, session):
        self.session = session

    @property
    def readStream(self):
        return _Reader(self.session)

    @property
    def conf(self):
        return types.SimpleNamespace(get=lambda key, default=None: LANDING if key == "skywatch.landing_root" else default)


def _table(name=None, **_):
    def wrap(fn):
        tables[name or fn.__name__] = fn
        return fn
    return wrap


fake = types.ModuleType("dlt")
fake.table = _table
fake.expect = lambda *a, **k: (lambda fn: fn)
fake.expect_or_drop = lambda *a, **k: (lambda fn: fn)
sys.modules["dlt"] = fake

source = open(os.path.join(os.getcwd(), "pipeline_medallion.py")).read()
exec(compile(source, "pipeline_medallion.py", "exec"), {"spark": _Spark(spark), "__name__": "pipeline_test"})

# COMMAND ----------
silver = tables["silver_positions"]().where("icao IS NOT NULL")     # the pipeline's expect_or_drop
silver.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{SCHEMA}.silver_positions")
out = spark.table(f"{SCHEMA}.silver_positions")
print(f"{SCHEMA}.silver_positions: {out.count():,} rows, {out.select('icao').distinct().count():,} aircraft")
