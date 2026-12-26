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
