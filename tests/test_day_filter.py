"""Thin-day filter for training (docs/THIN_DAY_EXCLUSION_PLAN.md). Written before the code.
Decisions (user, 2026-12-30): option A (join to gold_day_quality.usable through lib/), opt-in `day_filter` (default all), refuse when the table
is missing or stale (never silently train on all days), stale = day coverage + counts, thresholds unchanged, the held-out day must be usable."""
import datetime as dt
from pathlib import Path

import pandas as pd
import pytest

from lib import day_filter as df
from lib import dq

ROOT = Path(__file__).resolve().parents[1]
T = dt.datetime


def quality(rows, **over):
    """rows: (day, training_rows, touchdowns, confirmed, usable)"""
    out = []
    for d, tr, td, c, u in rows:
        out.append({"day": d, "training_rows": tr, "touchdowns": td, "confirmed_touchdowns": c,
                    "confirmed_share": c / td if td else None, "usable": u, "reasons": None if u else "thin",
                    "min_training_rows": dq.MIN_TRAINING_ROWS, "min_confirmed_share": dq.MIN_CONFIRMED_SHARE, **over})
    return pd.DataFrame(out)


def fresh(rows):
    return pd.DataFrame([{"day": d, "training_rows": tr, "touchdowns": td, "confirmed": c} for d, tr, td, c, _ in rows])


ROWS = [("2024-06-01", 20000, 1000, 990, True), ("2025-09-01", 3975, 971, 578, False), ("2026-12-01", 18000, 900, 899, True)]


# ---------------------------------------------------------------------------------------------- mode and days
def test_the_mode_is_all_or_usable_and_anything_else_is_refused():
    assert df.parse_mode("all") == "all" and df.parse_mode(" Usable ") == "usable"
    for bad in ("", "none", "thin", None, "usable,all"):
        with pytest.raises(ValueError, match="day_filter"):
            df.parse_mode(bad)


def test_usable_days_are_exactly_the_flagged_days_in_order():
    q = quality(ROWS)
    assert df.usable_days(q) == ["2024-06-01", "2026-12-01"]
    q.loc[0, "usable"] = None
    assert df.usable_days(q) == ["2026-12-01"]                      # an unknown flag is never treated as usable


def test_the_boundary_days_through_the_real_rule():
    counts = pd.DataFrame([("a", 16500, 100, 95), ("b", 16499, 100, 95), ("c", 16500, 100, 94)],
                          columns=["day", "training_rows", "touchdowns", "confirmed"])
    q = dq.day_quality_table(counts)
    assert df.usable_days(q) == ["a"]                               # exactly 16,500 rows and exactly 95 % are usable


# ------------------------------------------------------------------------------------------ check_day_quality
def test_a_consistent_table_returns_its_usable_days():
    assert df.check_day_quality(quality(ROWS), fresh(ROWS), "2024-06-01") == ["2024-06-01", "2026-12-01"]
    assert df.check_day_quality(quality(ROWS), fresh(ROWS), dt.date(2026, 12, 1)) == ["2024-06-01", "2026-12-01"]


def test_every_failure_has_its_own_named_error_and_returns_nothing():
    f = fresh(ROWS)
    cases = [
        (df.StaleTableError, quality(ROWS[:2]), f, "2024-06-01"),                                     # a day is missing from the table
        (df.StaleTableError, quality(ROWS + [("2027-01-01", 20000, 900, 899, True)]), f, "2024-06-01"),  # the table has a day gold no longer has
        (df.StaleTableError, quality([(*ROWS[0][:1], 19999, *ROWS[0][2:])] + ROWS[1:]), f, "2024-06-01"),  # training rows changed
        (df.StaleTableError, quality([(ROWS[0][0], 20000, 1001, 990, True)] + ROWS[1:]), f, "2024-06-01"),  # touchdowns changed
        (df.StaleTableError, quality([(ROWS[0][0], 20000, 1000, 989, True)] + ROWS[1:]), f, "2024-06-01"),  # confirmed changed
        (df.StaleTableError, quality(ROWS).drop(columns=["usable"]), f, "2024-06-01"),                   # not the expected table
        (df.ThresholdMismatchError, quality(ROWS, min_training_rows=16000), f, "2024-06-01"),
        (df.ThresholdMismatchError, quality(ROWS, min_confirmed_share=0.9), f, "2024-06-01"),
        (df.ThresholdMismatchError, quality(ROWS, min_training_rows=17000), f, "2024-06-01"),                 # higher than lib/dq.py also differs
        (df.ThresholdMismatchError, quality(ROWS, min_confirmed_share=0.99), f, "2024-06-01"),
        (df.NoUsableDaysError, quality([(*r[:4], False) for r in ROWS]), f, "2024-06-01"),
        (df.HeldOutDayNotUsableError, quality(ROWS), f, "2025-09-01"),                                  # the held-out day is thin
        (df.HeldOutDayNotUsableError, quality(ROWS), f, "2031-01-01"),                                  # the held-out day is not in the table
    ]
    for err, q, fr, test_day in cases:
        with pytest.raises(err) as e:
            df.check_day_quality(q, fr, test_day)
        assert isinstance(e.value, df.DayFilterError) and str(e.value)          # a reason is always given


def test_an_empty_table_with_gold_days_is_stale_not_a_pass():
    empty = quality(ROWS).iloc[0:0]
    with pytest.raises(df.StaleTableError):
        df.check_day_quality(empty, fresh(ROWS), "2024-06-01")
    with pytest.raises(df.NoUsableDaysError):
        df.check_day_quality(empty, fresh([]), "2024-06-01")


def test_the_error_names_the_offending_days():
    with pytest.raises(df.StaleTableError, match="2026-12-01"):
        df.check_day_quality(quality(ROWS[:2]), fresh(ROWS), "2024-06-01")


# ------------------------------------------------------------------------------------------------- Spark
def views(spark, tds, tracks):
    spark.createDataFrame(tds, "seg_id string, touchdown_ts timestamp, touchdown_confidence string") \
        .createOrReplaceGlobalTempView("gold_touchdowns")
    spark.createDataFrame(tracks, "seg_id string, snapshot_ts timestamp, minutes_to_touchdown double, "
                                  "dist_to_apt_nm double, alt_ft double, gs_kt double") \
        .createOrReplaceGlobalTempView("gold_arrival_tracks")


def toy(spark):
    ok = (10.0, 1000.0, 120.0)
    tds = [("a", T(2024, 6, 1, 12), "confirmed"), ("b", T(2024, 6, 2, 12), "confirmed"), ("c", T(2024, 6, 3, 12), "confirmed")]
    tracks = [("a", T(2024, 6, 1, 11, i), 5.0 - i * 0.1, *ok) for i in range(5)] \
        + [("b", T(2024, 6, 2, 11, i), 5.0 - i * 0.1, *ok) for i in range(3)] \
        + [("c", T(2024, 6, 3, 11, i), 5.0 - i * 0.1, *ok) for i in range(4)]
    views(spark, tds, tracks)
    return spark.table("global_temp.gold_arrival_tracks")


def publish_quality(spark, usable_by_day):
    counts = spark.sql(dq.day_counts_sql("global_temp", 1)).toPandas()
    rows = [(r.day, int(r.training_rows), int(r.touchdowns), int(r.confirmed), usable_by_day[r.day]) for r in counts.itertuples()]
    q = quality(rows)
    spark.createDataFrame(q.astype(object).where(q.notna(), None), dq.QUALITY_DDL).createOrReplaceGlobalTempView("gold_day_quality")
    return rows


def test_missing_table_refuses_in_spark(spark):
    toy(spark)
    spark.catalog.dropGlobalTempView("gold_day_quality")
    with pytest.raises(df.MissingTableError, match="gold_day_quality"):
        df.load_usable_days(spark, "global_temp", "2024-06-01", min_touchdowns=1)


def test_the_filtered_frame_has_exactly_the_usable_days_and_every_row_of_them(spark):
    sdf = toy(spark)
    publish_quality(spark, {"2024-06-01": True, "2024-06-02": False, "2024-06-03": True})
    out, days = df.apply_day_filter(spark, sdf, "usable", "global_temp", "2024-06-01", min_touchdowns=1)
    assert days == ["2024-06-01", "2024-06-03"]
    got = out.toPandas()
    assert sorted(got.seg_id.unique()) == ["a", "c"] and len(got) == 5 + 4        # no row of the thin day, every row of the usable ones
    assert len(got) == sdf.count() - 3                                            # unfiltered minus the thin day's rows
    assert out.schema == sdf.schema                                               # same columns and dtypes in and out


def test_all_returns_the_same_frame_and_never_touches_spark_or_the_table():
    class Boom:
        def __getattr__(self, name):
            raise AssertionError(f"day_filter=all must not use spark ({name})")
    sentinel = object()
    out, days = df.apply_day_filter(Boom(), sentinel, "all", "s", "2024-06-01")
    assert out is sentinel and days is None


def test_with_every_day_usable_the_output_equals_todays_query(spark):
    sdf = toy(spark)
    publish_quality(spark, {"2024-06-01": True, "2024-06-02": True, "2024-06-03": True})
    out, days = df.apply_day_filter(spark, sdf, "usable", "global_temp", "2024-06-02", min_touchdowns=1)
    key = ["seg_id", "snapshot_ts"]
    assert days == ["2024-06-01", "2024-06-02", "2024-06-03"]
    assert out.toPandas().sort_values(key).reset_index(drop=True).equals(sdf.toPandas().sort_values(key).reset_index(drop=True))


def test_a_table_built_before_new_days_arrived_refuses(spark):
    sdf = toy(spark)
    publish_quality(spark, {"2024-06-01": True, "2024-06-02": True, "2024-06-03": True})
    ok = (10.0, 1000.0, 120.0)
    views(spark, [("a", T(2024, 6, 1, 12), "confirmed"), ("b", T(2024, 6, 2, 12), "confirmed"), ("c", T(2024, 6, 3, 12), "confirmed"),
                  ("d", T(2024, 6, 4, 12), "confirmed")],
          [("d", T(2024, 6, 4, 11), 5.0, *ok)] + [tuple(r) for r in sdf.collect()])
    with pytest.raises(df.StaleTableError, match="2024-06-04"):
        df.apply_day_filter(spark, spark.table("global_temp.gold_arrival_tracks"), "usable", "global_temp", "2024-06-01", min_touchdowns=1)


# ------------------------------------------------------------------------ notebooks and jobs: opt-in, default all
def test_train_eta_has_the_opt_in_widget_and_filters_before_the_arrival_frame_is_built():
    src = (ROOT / "src" / "train_eta.py").read_text()
    assert 'dbutils.widgets.text("day_filter", "all")' in src
    assert "day_filter.apply_day_filter(" in src and "day_filter.parse_mode(" in src
    assert src.index("day_filter.apply_day_filter(") < src.index("pdf = eta_pandas(")
    assert src.index("confirmed_segs") < src.index("day_filter.apply_day_filter(")
    assert 'set_model_version_tag(MODEL_NAME, mv.version, "day_filter", DAY_FILTER)' in src      # every model says how it was trained
    assert "except df_err" not in src and "NOT READY" not in src                                 # a refusal fails the job, it does not "exit" successfully


def test_the_default_is_all_everywhere():
    import yaml
    for path, task in (("resources/skywatch.retrain.job.yml", "train_eta"), ("serving_staging/resources/skywatch.train.job.yml", "train")):
        job = yaml.safe_load((ROOT / path).read_text())["resources"]["jobs"]
        tasks = [t for j in job.values() for t in j["tasks"] if t["task_key"] == task]
        assert tasks and tasks[0]["notebook_task"]["base_parameters"]["day_filter"] == "${var.eta_day_filter}", path
    for path in ("databricks.yml", "serving_staging/databricks.yml"):
        assert yaml.safe_load((ROOT / path).read_text())["variables"]["eta_day_filter"]["default"] == "all", path


def test_no_other_trainer_got_the_filter():
    for name in ("train_eta_weather", "train_eta_transformer", "train_hold_risk", "monitor", "run_experiment", "run_intervals"):
        assert "day_filter" not in (ROOT / "src" / f"{name}.py").read_text(), name
