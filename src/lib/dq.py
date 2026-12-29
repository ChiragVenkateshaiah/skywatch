"""Data-quality gates (docs/DATA_SCALEUP_PLAN.md §3 rule 3) — pure Python, no Spark.

A *day* is usable for training only if it has enough training rows AND nearly all of its touchdowns are
`confirmed`. Sparse-cadence days (180 s) fail both: on the production source they have about 3.5-4.7 k
training rows and 54-62 % confirmed touchdowns, against 20-28 k rows and 98-100 % for 60 s days
(measured 2026-12-09 on 27 monthly days; see tests/test_dq.py). The thresholds sit in that gap.

`day_counts_sql` is the one definition of "training rows" and "confirmed touchdown" per day: the same
filters `src/run_experiment.py` applies. Keep the two in step.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

MIN_TRAINING_ROWS = 16_500          # 80 % of the lowest 60 s day measured so far (20,434)
MIN_CONFIRMED_SHARE = 0.95
USABLE, THIN = "USABLE", "THIN"


@dataclass(frozen=True)
class DayQuality:
    day: str
    training_rows: int
    touchdowns: int
    confirmed: int
    confirmed_share: float | None
    status: str
    reasons: tuple[str, ...]

    @property
    def usable(self) -> bool:
        return self.status == USABLE


def usable_day(day: str, training_rows: int, touchdowns: int, confirmed: int, *,
               min_rows: int = MIN_TRAINING_ROWS, min_share: float = MIN_CONFIRMED_SHARE) -> DayQuality:
    """USABLE when `training_rows >= min_rows` and `confirmed / touchdowns >= min_share`; otherwise THIN
    with every failed condition named. Inputs that cannot be true raise ValueError (a bad count must
    stop the load, not be classified)."""
    if min(training_rows, touchdowns, confirmed) < 0:
        raise ValueError(f"{day}: counts must not be negative")
    if confirmed > touchdowns:
        raise ValueError(f"{day}: {confirmed} confirmed touchdowns out of {touchdowns}")
    reasons = []
    if training_rows < min_rows:
        reasons.append(f"{training_rows:,} training rows (need {min_rows:,})")
    share = confirmed / touchdowns if touchdowns else None
    if share is None:
        reasons.append("no touchdowns")
    elif confirmed * 10_000 < touchdowns * round(min_share * 10_000):     # integers: no float edge at exactly 95 %
        reasons.append(f"{share:.1%} of touchdowns confirmed (need {min_share:.0%})")
    return DayQuality(day, training_rows, touchdowns, confirmed, share, THIN if reasons else USABLE, tuple(reasons))


def classify_days(counts: pd.DataFrame, **kw) -> pd.DataFrame:
    """`counts` has columns day, training_rows, touchdowns, confirmed. Returns it plus
    confirmed_share, status and reason, sorted by day."""
    out = []
    for r in counts.sort_values("day").itertuples(index=False):
        q = usable_day(str(r.day), int(r.training_rows), int(r.touchdowns), int(r.confirmed), **kw)
        out.append({"day": q.day, "training_rows": q.training_rows, "touchdowns": q.touchdowns,
                    "confirmed": q.confirmed, "confirmed_share": q.confirmed_share,
                    "status": q.status, "reason": "; ".join(q.reasons)})
    return pd.DataFrame(out, columns=["day", "training_rows", "touchdowns", "confirmed",
                                      "confirmed_share", "status", "reason"])


def day_counts_sql(schema: str, min_touchdowns: int = 1) -> str:
    """Per touchdown day: all touchdowns, confirmed touchdowns, and the training rows the experiment
    runner would use (confirmed segments, minutes_to_touchdown 0.5-40, distance and altitude known,
    ground speed above 60 kt)."""
    return f"""
WITH td AS (
  SELECT date_format(touchdown_ts, 'yyyy-MM-dd') AS day, count(*) AS touchdowns,
         sum(CASE WHEN touchdown_confidence = 'confirmed' THEN 1 ELSE 0 END) AS confirmed
  FROM {schema}.gold_touchdowns GROUP BY 1),
tr AS (
  SELECT date_format(t.snapshot_ts, 'yyyy-MM-dd') AS day, count(*) AS training_rows
  FROM {schema}.gold_arrival_tracks t JOIN {schema}.gold_touchdowns g ON t.seg_id = g.seg_id
  WHERE g.touchdown_confidence = 'confirmed' AND t.minutes_to_touchdown BETWEEN 0.5 AND 40
    AND t.dist_to_apt_nm IS NOT NULL AND t.alt_ft IS NOT NULL AND t.gs_kt > 60
  GROUP BY 1)
SELECT td.day, coalesce(tr.training_rows, 0) AS training_rows, td.touchdowns, td.confirmed
FROM td LEFT JOIN tr ON td.day = tr.day
WHERE td.touchdowns >= {int(min_touchdowns)}
ORDER BY td.day""".strip()


QUALITY_COLUMNS = ["day", "training_rows", "touchdowns", "confirmed_touchdowns", "confirmed_share", "usable",
                   "reasons", "min_training_rows", "min_confirmed_share"]
QUALITY_DDL = ("day string, training_rows bigint, touchdowns bigint, confirmed_touchdowns bigint, "
               "confirmed_share double, usable boolean, reasons string, min_training_rows int, "
               "min_confirmed_share double")


def day_quality_table(counts: pd.DataFrame, *, min_rows: int = MIN_TRAINING_ROWS,
                      min_share: float = MIN_CONFIRMED_SHARE) -> pd.DataFrame:
    """The rows of `gold_day_quality`. `counts` has columns day, training_rows, touchdowns, confirmed.
    One row per day, sorted by day: the counts, `usable` (Python bool), `reasons` (every failed condition,
    joined by "; ", None when usable) and the thresholds that were applied. The decision is
    `usable_day()`; nothing here compares numbers itself."""
    out = []
    for r in counts.sort_values("day").itertuples(index=False):
        q = usable_day(str(r.day), int(r.training_rows), int(r.touchdowns), int(r.confirmed),
                       min_rows=min_rows, min_share=min_share)
        out.append((q.day, q.training_rows, q.touchdowns, q.confirmed, q.confirmed_share, q.usable,
                    "; ".join(q.reasons) or None, int(min_rows), float(min_share)))
    return pd.DataFrame(out, columns=QUALITY_COLUMNS)


def day_quality_dataframe(spark, schema: str, min_touchdowns: int = 20):
    """Spark DataFrame for `gold_day_quality`: `day_counts_sql` (one small query), the rule in Python,
    then back to Spark with an explicit schema. Days with fewer than `min_touchdowns` touchdowns are
    left out (spill-over dates), the same cut as `gold_demand_15m`. `spark` is a SparkSession."""
    counts = spark.sql(day_counts_sql(schema, min_touchdowns)).toPandas()
    table = day_quality_table(counts)
    rows = [(r.day, r.training_rows, r.touchdowns, r.confirmed_touchdowns,
             None if pd.isna(r.confirmed_share) else float(r.confirmed_share),
             bool(r.usable), r.reasons, r.min_training_rows, r.min_confirmed_share)
            for r in table.itertuples(index=False)]
    return spark.createDataFrame(rows, QUALITY_DDL)
