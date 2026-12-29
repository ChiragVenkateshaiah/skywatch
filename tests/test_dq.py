"""lib/dq.py: the usable-day gate (docs/DATA_SCALEUP_PLAN.md §3 rule 3)."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lib import dq  # noqa: E402

# The 27 monthly days of the production source, measured 2026-12-09: (day, training rows, touchdowns, confirmed).
REAL = [
    ("2024-06-01", 25591, 1125, 1119), ("2024-07-01", 23459, 1105, 1092), ("2024-08-01", 25017, 1165, 1159),
    ("2024-09-01", 20883, 937, 935), ("2024-10-01", 25144, 1161, 1153), ("2024-11-01", 21455, 981, 974),
    ("2024-12-01", 27557, 1219, 1210), ("2025-01-01", 20434, 923, 914), ("2025-02-01", 23118, 1021, 1017),
    ("2025-03-01", 24955, 1091, 1080), ("2025-04-01", 26744, 1243, 1233), ("2025-05-01", 26003, 1153, 1148),
    ("2025-06-01", 24516, 1129, 1119), ("2025-07-01", 24672, 1055, 1052), ("2025-08-01", 25626, 1146, 1142),
    ("2025-09-01", 3975, 971, 578), ("2025-11-01", 3510, 810, 496), ("2026-01-01", 3529, 878, 517),
    ("2026-03-01", 3869, 938, 579), ("2026-05-01", 4053, 1066, 575), ("2026-06-01", 4662, 1067, 647),
    ("2026-07-01", 24897, 1093, 1082), ("2026-08-01", 24083, 1138, 1128), ("2026-09-01", 22581, 1087, 1074),
    ("2026-10-01", 25050, 1150, 1135), ("2026-11-01", 21488, 922, 916), ("2026-12-01", 26204, 1237, 1220),
]


def test_a_day_at_the_row_floor_is_usable_and_one_row_less_is_thin():
    assert dq.usable_day("d", 16_500, 1000, 1000).usable
    q = dq.usable_day("d", 16_499, 1000, 1000)
    assert q.status == dq.THIN and "16,499 training rows (need 16,500)" in q.reasons[0]


def test_a_day_at_exactly_95_percent_confirmed_is_usable_and_one_touchdown_less_is_thin():
    assert dq.usable_day("d", 20_000, 1000, 950).usable
    q = dq.usable_day("d", 20_000, 1000, 949)
    assert q.status == dq.THIN and "94.9%" in q.reasons[0]


def test_integer_comparison_has_no_float_edge():
    assert dq.usable_day("d", 20_000, 60, 57).usable        # 57/60 is exactly 95 %
    assert not dq.usable_day("d", 20_000, 59, 56).usable    # 94.9 %
    assert dq.usable_day("d", 20_000, 20, 19).usable        # 19/20 = 95 %


def test_every_failed_condition_is_named():
    q = dq.usable_day("d", 3_000, 900, 500)
    assert q.status == dq.THIN and len(q.reasons) == 2


def test_no_touchdowns_is_thin_not_a_crash():
    q = dq.usable_day("d", 0, 0, 0)
    assert q.status == dq.THIN and q.confirmed_share is None and "no touchdowns" in q.reasons


@pytest.mark.parametrize("args", [(-1, 10, 5), (100, -1, 0), (100, 10, 11)])
def test_counts_that_cannot_be_true_stop_the_load(args):
    with pytest.raises(ValueError):
        dq.usable_day("d", *args)


def test_custom_thresholds_are_respected():
    assert dq.usable_day("d", 100, 10, 8, min_rows=50, min_share=0.8).usable
    assert not dq.usable_day("d", 100, 10, 7, min_rows=50, min_share=0.8).usable


def test_the_real_measured_days_split_cleanly_into_dense_and_sparse():
    df = dq.classify_days(pd.DataFrame(REAL, columns=["day", "training_rows", "touchdowns", "confirmed"]))
    sparse = {"2025-09-01", "2025-11-01", "2026-01-01", "2026-03-01", "2026-05-01", "2026-06-01"}
    assert set(df[df.status == dq.THIN].day) == sparse
    assert (df.status == dq.USABLE).sum() == 21
    dense = df[df.status == dq.USABLE]
    assert dense.training_rows.min() >= dq.MIN_TRAINING_ROWS * 1.2          # a wide margin, not an edge case
    assert df[df.status == dq.THIN].training_rows.max() < dq.MIN_TRAINING_ROWS / 3


def test_classify_days_sorts_and_fills_the_columns():
    df = dq.classify_days(pd.DataFrame([("2024-02-01", 20000, 100, 100), ("2024-01-01", 100, 10, 1)],
                                       columns=["day", "training_rows", "touchdowns", "confirmed"]))
    assert list(df.day) == ["2024-01-01", "2024-02-01"] and list(df.status) == [dq.THIN, dq.USABLE]
    assert df.loc[0, "reason"].count(";") == 1 and df.loc[1, "reason"] == ""


def test_the_sql_uses_the_same_row_filters_as_the_experiment_runner():
    sql = dq.day_counts_sql("skywatch.stream")
    runner = (ROOT / "src" / "run_experiment.py").read_text()
    for needle in ("between(0.5, 40)", "gs_kt\") > 60", "touchdown_confidence\") == \"confirmed\""):
        assert needle in runner
    for needle in ("BETWEEN 0.5 AND 40", "gs_kt > 60", "touchdown_confidence = 'confirmed'",
                   "skywatch.stream.gold_touchdowns", "dist_to_apt_nm IS NOT NULL", "alt_ft IS NOT NULL"):
        assert needle in sql


# ---- day_quality_table: the row written to gold_day_quality (backlog B6) ---------------------------

COLS = ["day", "training_rows", "touchdowns", "confirmed_touchdowns", "confirmed_share", "usable", "reasons",
        "min_training_rows", "min_confirmed_share"]


def _table(*rows):
    return dq.day_quality_table(pd.DataFrame(rows, columns=["day", "training_rows", "touchdowns", "confirmed"]))


def test_table_has_the_documented_columns_and_python_bools():
    t = _table(("2024-06-01", 25591, 1125, 1119))
    assert list(t.columns) == COLS
    r = t.iloc[0]
    assert bool(r.usable) is True and r.reasons is None
    assert (r.confirmed_touchdowns, r.min_training_rows, r.min_confirmed_share) == (1119, 16_500, 0.95)
    assert r.confirmed_share == pytest.approx(1119 / 1125)


@pytest.mark.parametrize("rows,td,conf,usable", [
    (16_500, 1000, 1000, True),     # exactly the row floor
    (16_499, 1000, 1000, False),    # one row under
    (20_000, 1000, 950, True),      # exactly 95 %
    (20_000, 1000, 949, False),     # one touchdown under 95 %
    (20_000, 20, 19, True),         # 95 % on a small count
    (20_000, 20, 18, False),
    (16_500, 1000, 950, True),      # both limits exactly
    (16_499, 1000, 949, False),     # both just missed
])
def test_table_boundaries(rows, td, conf, usable):
    assert bool(_table(("d", rows, td, conf)).iloc[0].usable) is usable


def test_table_names_every_failed_condition_and_none_when_usable():
    both = _table(("d", 16_499, 1000, 949)).iloc[0]
    assert bool(both.usable) is False and both.reasons.count(";") == 1
    assert "16,499 training rows" in both.reasons and "94.9%" in both.reasons
    assert _table(("d", 16_499, 1000, 1000)).iloc[0].reasons.startswith("16,499 training rows")
    assert "94.9%" in _table(("d", 20_000, 1000, 949)).iloc[0].reasons


def test_table_day_without_touchdowns_is_thin_with_null_share():
    r = _table(("d", 20_000, 0, 0)).iloc[0]
    assert bool(r.usable) is False and r.reasons == "no touchdowns" and pd.isna(r.confirmed_share)


def test_table_matches_usable_day_on_the_real_days_and_sorts_by_day():
    t = _table(*reversed(REAL))
    assert list(t.day) == sorted(d for d, *_ in REAL)
    assert int(t.usable.sum()) == 21 and int((~t.usable.astype(bool)).sum()) == 6


def test_table_rejects_impossible_counts():
    with pytest.raises(ValueError):
        _table(("d", 20_000, 10, 11))
    with pytest.raises(ValueError):
        _table(("d", -1, 10, 10))


def test_table_empty_input_gives_empty_frame_with_columns():
    t = _table()
    assert len(t) == 0 and list(t.columns) == COLS


def test_table_custom_thresholds_are_recorded():
    r = dq.day_quality_table(pd.DataFrame([("d", 100, 10, 9)], columns=["day", "training_rows", "touchdowns", "confirmed"]),
                             min_rows=100, min_share=0.9).iloc[0]
    assert bool(r.usable) is True and (r.min_training_rows, r.min_confirmed_share) == (100, 0.9)


# ---- Spark: the SQL and the schema the build writes (local session, global temp views) --------------

def _views(spark, tds, tracks):
    spark.createDataFrame(tds, "seg_id string, touchdown_ts timestamp, touchdown_confidence string") \
        .createOrReplaceGlobalTempView("gold_touchdowns")
    spark.createDataFrame(tracks, "seg_id string, snapshot_ts timestamp, minutes_to_touchdown double, "
                                  "dist_to_apt_nm double, alt_ft double, gs_kt double") \
        .createOrReplaceGlobalTempView("gold_arrival_tracks")


def test_spark_day_quality_dataframe(spark):
    import datetime as dt
    t = dt.datetime
    tds = [("a", t(2024, 6, 1, 12), "confirmed"), ("b", t(2024, 6, 1, 13), "inferred"),
           ("c", t(2024, 7, 1, 12), "confirmed")]
    ok = (10.0, 1000.0, 120.0)
    tracks = [("a", t(2024, 6, 1, 11), 5.0, *ok), ("a", t(2024, 6, 1, 11, 1), 4.0, *ok),
              ("a", t(2024, 6, 1, 11, 2), 0.2, *ok),                      # too close to touchdown
              ("a", t(2024, 6, 1, 11, 3), 3.0, 10.0, 1000.0, 50.0),       # too slow
              ("b", t(2024, 6, 1, 12), 5.0, *ok),                          # inferred segment
              ("c", t(2024, 7, 1, 11), 5.0, *ok)]
    _views(spark, tds, tracks)
    df = dq.day_quality_dataframe(spark, "global_temp", min_touchdowns=1)
    assert df.schema.simpleString() == ("struct<day:string,training_rows:bigint,touchdowns:bigint,"
                                        "confirmed_touchdowns:bigint,confirmed_share:double,usable:boolean,"
                                        "reasons:string,min_training_rows:int,min_confirmed_share:double>")
    rows = {r.day: r for r in df.collect()}
    assert set(rows) == {"2024-06-01", "2024-07-01"}
    j = rows["2024-06-01"]
    assert (j.training_rows, j.touchdowns, j.confirmed_touchdowns) == (2, 2, 1)
    assert j.usable is False and "2 training rows" in j.reasons and "50.0%" in j.reasons
    assert rows["2024-07-01"].training_rows == 1


def test_spark_min_touchdowns_drops_spill_over_days(spark):
    import datetime as dt
    _views(spark, [("a", dt.datetime(2024, 6, 1, 12), "confirmed")], [])
    assert dq.day_quality_dataframe(spark, "global_temp", min_touchdowns=2).count() == 0
    r = dq.day_quality_dataframe(spark, "global_temp", min_touchdowns=1).first()
    assert r.training_rows == 0 and r.usable is False


def test_custom_share_is_rounded_not_truncated_in_integer_basis_points():
    # 0.57 * 10_000 is 5699.999...: truncating would let 56.99 % pass a 57 % bar.
    assert not dq.usable_day("d", 20_000, 10_000, 5_699, min_share=0.57).usable
    assert dq.usable_day("d", 20_000, 10_000, 5_700, min_share=0.57).usable


def test_build_gold_writes_gold_day_quality_in_full_mode_only():
    """The notebook cannot run offline (dbutils, Delta); check the wiring by reading it."""
    import ast
    src = (ROOT / "src" / "build_gold.py").read_text()
    tree = ast.parse(src)
    assert "gold_day_quality" in src and "dq.day_quality_dataframe(spark, S, " in src
    ifs = [n for n in tree.body if isinstance(n, ast.If) and "CREATE OR REPLACE TABLE" in ast.get_source_segment(src, n)
           and "gold_day_quality" in ast.get_source_segment(src, n)]
    assert len(ifs) == 1 and ast.get_source_segment(src, ifs[0].test) == 'MODE == "full"'
    assert "CREATE OR REPLACE TABLE {S}.gold_day_quality" in ast.get_source_segment(src, ifs[0])
    # additive: no existing gold table reads it
    others = src.replace(ast.get_source_segment(src, ifs[0]), "")
    assert "FROM {S}.gold_day_quality" not in others and "JOIN {S}.gold_day_quality" not in others
