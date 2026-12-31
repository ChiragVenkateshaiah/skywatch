"""As-of scoring of a collection window (docs/COLLECTION_WINDOW_PLAN.md). Written before the code.

The idea: after a window, reconstruct what the scorers would have said at each moment T, using only data at or before T, so the predictions
have real outcomes. It is valid only if nothing at T depends on later rows; the tests pin that on real Spark frames.
"""
import datetime as dt
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from lib import window_asof as wa

ROOT = Path(__file__).resolve().parents[1]
UTC = dt.timezone.utc


def t(h, m=0, d=31):
    return dt.datetime(2026, 12, d, h, m, tzinfo=UTC)


# ---------------------------------------------------------------------------------------------------------------- as-of times
def test_default_window_gives_sixteen_times_from_half_past_the_start_to_an_hour_before_the_end():
    ts = wa.asof_times(t(19), t(23))
    assert ts[0] == t(19, 30) and ts[-1] == t(22, 0) and len(ts) == 16
    assert all(b - a == dt.timedelta(minutes=10) for a, b in zip(ts, ts[1:]))


def test_every_time_leaves_the_lead_out_for_outcomes_and_the_end_time_is_not_used():
    ts = wa.asof_times(t(19), t(23), step_min=15, first_after_min=0, lead_out_min=90)
    assert ts[0] == t(19) and ts[-1] == t(21, 30) and t(21, 30) + dt.timedelta(minutes=90) == t(23)


@pytest.mark.parametrize("kw", [dict(step_min=0), dict(step_min=-5), dict(first_after_min=-1), dict(lead_out_min=-1)])
def test_bad_numbers_are_refused(kw):
    with pytest.raises(ValueError):
        wa.asof_times(t(19), t(23), **kw)


def test_a_window_too_short_for_a_single_time_is_refused_not_empty():
    with pytest.raises(ValueError):
        wa.asof_times(t(19), t(20, 15))                   # 30 min in, but only 15 min left for outcomes after the 60-minute lead-out
    with pytest.raises(ValueError):
        wa.asof_times(t(23), t(19))


def test_naive_datetimes_are_refused_so_a_local_clock_cannot_sneak_in():
    with pytest.raises(ValueError):
        wa.asof_times(dt.datetime(2026, 12, 31, 19), dt.datetime(2026, 12, 31, 23))


# ------------------------------------------------------------------------------- the Model 1 query matches score_eta's
def _score_eta_sql(read="S", fresh=1, dist=120.0):
    src = (ROOT / "src" / "score_eta.py").read_text()
    a = src.index('scoring_sdf = add_eta_features(spark.sql(f"""') + len('scoring_sdf = add_eta_features(spark.sql(f"""')
    b = src.index('"""))', a)
    body = src[a:b]
    return body.replace("{READ_STREAM}", read).replace("{FRESHNESS_MIN}", str(fresh)).replace("{MAX_DIST_NM}", str(dist))


def norm(s):
    return re.sub(r"--[^\n]*", "", re.sub(r"\s+", " ", re.sub(r"--[^\n]*", "", s))).replace("( ", "(").replace(" )", ")").strip()


def test_without_an_as_of_time_the_builder_reproduces_score_etas_query_exactly():
    """Keep in sync: if score_eta's query changes, this fails and the as-of version must follow."""
    assert norm(wa.inbound_sql("S", 1, 120.0)) == norm(_score_eta_sql("S", 1, 120.0))


def test_with_an_as_of_time_only_the_latest_window_filter_changes():
    live = norm(wa.inbound_sql("S", 1, 120.0))
    asof = norm(wa.inbound_sql("S", 1, 120.0, asof_ts=t(19, 30)))
    assert "SELECT max(snapshot_ts) FROM S.gold_tracks" in live and "SELECT max(snapshot_ts)" not in asof
    assert "snapshot_ts <= TIMESTAMP '2026-12-31T19:30:00+00:00'" in asof
    assert "snapshot_ts >= TIMESTAMP '2026-12-31T19:30:00+00:00' - INTERVAL 1 MINUTES" in asof
    # everything after the window filter is identical
    assert live.split("inbound_ct AS")[1] == asof.split("inbound_ct AS")[1]


def test_the_as_of_time_must_have_a_timezone():
    with pytest.raises(ValueError):
        wa.inbound_sql("S", 1, 120.0, asof_ts=dt.datetime(2026, 12, 31, 19, 30))


# ------------------------------------------------------------------------------ the causality property on real Spark frames
TRACK_COLS = ["icao", "callsign", "ac_type", "apt_icao", "snapshot_ts", "lat", "lon", "alt_ft", "gs_kt", "dist_to_apt_nm", "bearing_to_apt",
              "heading_err_deg", "vrate_fpm", "closure_kt", "turn_rate_dps", "sel_altitude_ft", "phase", "inbound_flag", "is_grounded"]


def track_rows():
    base = dt.datetime(2026, 12, 31, 19, 0)         # naive UTC in the test frame; the session time zone is pinned to UTC
    rows = []
    def add(icao, minute, dist, grounded=False, inbound=True, gs=180.0):
        rows.append((icao, icao, "B738", "KATL", base + dt.timedelta(minutes=minute), 33.0, -84.0, 3000.0, float(gs), float(dist), 90.0, 10.0, -600.0, 5.0, 0.1, 3000.0,
                     "descent", inbound, grounded))
    for m in range(0, 61):                               # AAA: reports every minute, always fresh, lands at minute 40 (grounded from then on)
        add("AAA", m, max(0.5, 40 - m), grounded=m >= 40)
    for m in range(0, 20):                               # BBB: reports until minute 19, then goes silent (a ghost)
        add("BBB", m, 30 - m)
    for m in range(30, 61):                              # CCC: only appears from minute 30
        add("CCC", m, 50 - (m - 30))
    for m in range(0, 61):                               # DDD: far away (200 nm): outside the 120 nm limit
        add("DDD", m, 200.0)
    return rows


@pytest.fixture()
def tracks(spark):
    spark.conf.set("spark.sql.session.timeZone", "UTC")
    spark.sql("DROP DATABASE IF EXISTS asof_t CASCADE")          # start clean: a managed table's folder can outlive a failed run
    spark.sql("CREATE DATABASE asof_t")
    spark.createDataFrame(track_rows(), TRACK_COLS).write.mode("overwrite").saveAsTable("asof_t.gold_tracks")
    base = dt.datetime(2026, 12, 31, 19, 0)
    cong = [(base + dt.timedelta(minutes=m), "KATL", ring, 3 + (m % 5)) for m in range(0, 61) for ring in ("00-40", "40-100", "100+")]
    spark.createDataFrame(cong, ["minute_ts", "apt_icao", "ring", "n_inbound"]).write.mode("overwrite").saveAsTable("asof_t.gold_congestion")
    yield spark
    spark.sql("DROP DATABASE IF EXISTS asof_t CASCADE")


def run_at(spark, asof, fresh=1):
    return spark.sql(wa.inbound_sql("asof_t", fresh, 120.0, asof_ts=asof)).toPandas().sort_values("icao").reset_index(drop=True)


def test_each_aircraft_is_scored_at_its_latest_report_at_or_before_t(tracks):
    out = run_at(tracks, t(19, 29))
    assert list(out["icao"]) == ["AAA"]                                          # BBB went silent at 19:19 (10 min ago), CCC's first report is 19:30, DDD is too far
    assert pd.Timestamp(out.loc[0, "snapshot_ts"]) == pd.Timestamp("2026-12-31 19:29:00")
    both = run_at(tracks, t(19, 30))                                             # at 19:30 CCC has just appeared (its first report is at T itself)
    assert list(both["icao"]) == ["AAA", "CCC"]


def test_a_ghost_is_included_by_a_wide_window_and_dropped_by_the_one_minute_window(tracks):
    assert list(run_at(tracks, t(19, 21), fresh=20)["icao"]) == ["AAA", "BBB"]      # the old 20-minute behaviour keeps the ghost
    assert list(run_at(tracks, t(19, 21), fresh=1)["icao"]) == ["AAA"]


def test_an_aircraft_that_has_landed_by_t_is_not_scored(tracks):
    assert "AAA" not in list(run_at(tracks, t(19, 50))["icao"])                      # grounded since minute 40: the latest row is grounded


def test_a_late_arriving_aircraft_appears_only_from_its_first_report(tracks):
    assert "CCC" not in list(run_at(tracks, t(19, 29))["icao"]) and "CCC" in list(run_at(tracks, t(19, 31))["icao"])


def test_causality_rows_after_t_never_change_the_answer_at_t(tracks):
    """The property the whole approach rests on: scoring as of T on the full table equals scoring on a table truncated at T."""
    full = run_at(tracks, t(19, 30))
    tracks.table("asof_t.gold_tracks").filter("snapshot_ts <= TIMESTAMP '2026-12-31 19:30:00'").write.mode("overwrite").saveAsTable("asof_t.gold_tracks_cut")
    tracks.table("asof_t.gold_congestion").filter("minute_ts <= TIMESTAMP '2026-12-31 19:30:00'").write.mode("overwrite").saveAsTable("asof_t.gold_congestion_cut")
    for name in ("gold_tracks", "gold_congestion"):
        tracks.sql(f"DROP TABLE asof_t.{name}")
        tracks.sql(f"ALTER TABLE asof_t.{name}_cut RENAME TO asof_t.{name}")
    cut = run_at(tracks, t(19, 30))
    pd.testing.assert_frame_equal(full, cut)


def test_the_inbound_count_comes_from_the_report_minute_not_a_later_one(tracks):
    out = run_at(tracks, t(19, 30))
    assert out.loc[0, "airport_inbound_count"] == 6          # minute 19:30: the 00-40 and 40-100 rings (3 + 3); the 100+ ring is excluded; minute 19:31 would give 8


# --------------------------------------------- the columns Model 1 uses are all causal (the as-of approach is valid for it)
def test_none_of_model_1s_features_or_the_scoring_filters_uses_a_whole_segment_column():
    gold = (ROOT / "src" / "build_gold.py").read_text()
    whole_segment = set(re.findall(r"(?:count\(\*\)|min\(snapshot_ts\)|max\(snapshot_ts\))\s+OVER \(PARTITION BY seg_id\) AS (\w+)", gold))
    assert {"seg_n_reports", "seg_start_ts", "seg_end_ts"} <= whole_segment, whole_segment     # the look-ahead columns exist...
    feats = (ROOT / "src" / "eta_features.py").read_text()
    sql = wa.inbound_sql("S", 1, 120.0, asof_ts=t(19, 30))
    for col in whole_segment:
        assert col not in feats and col not in sql, col                                      # ...and Model 1 never reads them


def test_the_columns_that_decide_inbound_use_only_the_current_and_preceding_rows():
    gold = (ROOT / "src" / "build_gold.py").read_text()
    assert "ROWS BETWEEN 2 PRECEDING AND CURRENT ROW" in gold and "ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW" in gold
    assert "FOLLOWING" not in gold.replace("UNBOUNDED PRECEDING AND CURRENT ROW", "").replace("2 PRECEDING AND CURRENT ROW", "")
    assert "lead(" not in gold.lower()


# ----------------------------------------------------------------------------------------------------- Model 2 as-of helpers
def test_demand_as_of_matches_score_demands_slot_and_weekday_rules():
    day, slot, dow = wa.demand_asof(t(19, 37))
    assert day == dt.date(2026, 12, 31) and slot == (19 * 60 + 37) // 15 == 78
    assert dow == 5                                     # Thursday: Spark dayofweek 1=Sunday .. 7=Saturday -> 5
    src = (ROOT / "src" / "score_demand.py").read_text()
    assert "current_slot = (now.hour * 60 + now.minute) // 15" in src and "isoweekday() % 7) + 1" in src


def test_demand_context_is_the_completed_bins_before_the_as_of_bin_with_zeros_for_gaps():
    counts = {0: 2, 1: 3, 3: 4, 77: 9, 78: 5, 79: 6}
    ctx = wa.demand_context(counts, 4)
    assert ctx == [2.0, 3.0, 0.0, 4.0]
    assert wa.demand_context(counts, 78)[-1] == 9.0 and len(wa.demand_context(counts, 78)) == 78   # bin 78 itself (in progress) is not context
    assert wa.demand_context({}, 3) == [0.0, 0.0, 0.0]


# ----------------------------------------------------------------------------------------------------- one prediction per landing
def scored():
    rows = []
    for icao, td in (("AAA", 100), ("BBB", 140)):
        for lead in (45.0, 22.0, 19.0, 5.0):
            rows.append({"icao": icao, "actual_touchdown_ts": pd.Timestamp("2026-12-31 19:00") + pd.Timedelta(minutes=td),
                         "actual_eta_min": lead, "predicted_eta_min": lead + 1.0, "dist_to_apt_nm": lead * 3, "snapshot_ts": pd.Timestamp("2026-12-31 19:00") + pd.Timedelta(minutes=td - lead),
                         "halfwidth_min": 2.0, "error_min": 1.0})
    return pd.DataFrame(rows)


def test_one_prediction_per_landing_closest_to_twenty_minutes_before_touchdown():
    out = wa.pick_one_per_landing(scored())
    assert len(out) == 2 and set(out["icao"]) == {"AAA", "BBB"} and list(out["actual_eta_min"]) == [19.0, 19.0]


def test_a_tie_picks_the_earlier_snapshot_and_an_empty_frame_gives_an_empty_frame():
    df = pd.concat([scored().iloc[[1]], scored().iloc[[1]].assign(actual_eta_min=18.0, snapshot_ts=pd.Timestamp("2026-12-31 20:50"))])
    out = wa.pick_one_per_landing(df, lead_min=20.0)
    assert len(out) == 1 and out.iloc[0]["actual_eta_min"] == 22.0                    # |22-20| = 2 ties |18-20| = 2: the earlier snapshot wins
    assert len(wa.pick_one_per_landing(scored().iloc[0:0])) == 0


def test_the_same_aircraft_landing_twice_is_two_landings():
    df = scored()
    again = df[df["icao"] == "AAA"].assign(actual_touchdown_ts=pd.Timestamp("2026-12-31 22:00"))
    assert len(wa.pick_one_per_landing(pd.concat([df, again]))) == 3


# -------------------------------------------------------------------------------------------------------------- coverage report
def test_coverage_summary_counts_distinct_landings_states_n_and_applies_the_70_percent_floor():
    rng = np.random.default_rng(1)
    n = 240
    df = pd.DataFrame({"error_min": rng.normal(0, 1.2, n), "halfwidth_min": 2.0, "dist_to_apt_nm": rng.uniform(5, 90, n)})
    s = wa.coverage_summary(df)
    assert s["n"] == 240 and s["enough"] is True and s["floor_pct"] == 70 and s["target_pct"] == 80
    assert 0.8 < s["coverage"] < 1.0 and s["below_floor"] is False
    assert [c["cut"] for c in s["by_distance"]] == ["<= 25 nm", "25-60 nm", "> 60 nm"] and sum(c["n"] for c in s["by_distance"]) == 240


def test_fewer_than_200_landings_is_insufficient_data_not_a_verdict():
    df = pd.DataFrame({"error_min": [0.1] * 150, "halfwidth_min": 2.0, "dist_to_apt_nm": 10.0})
    s = wa.coverage_summary(df)
    assert s["enough"] is False and s["verdict"] == "insufficient data" and s["n"] == 150


def test_coverage_below_the_floor_is_flagged_and_a_row_without_a_width_is_never_covered():
    df = pd.DataFrame({"error_min": [3.0] * 220 + [0.0] * 20, "halfwidth_min": 2.0, "dist_to_apt_nm": 10.0})
    s = wa.coverage_summary(df)
    assert s["below_floor"] is True and s["verdict"] == "below the floor"
    nan = pd.DataFrame({"error_min": [0.0] * 220, "halfwidth_min": np.nan, "dist_to_apt_nm": 10.0})
    assert wa.coverage_summary(nan)["coverage"] == 0.0


def test_an_empty_frame_summarises_without_dividing_by_zero():
    s = wa.coverage_summary(pd.DataFrame({"error_min": [], "halfwidth_min": [], "dist_to_apt_nm": []}))
    assert s["n"] == 0 and s["coverage"] is None and s["verdict"] == "insufficient data"


# -------------------------------------------------------------------------------------------------------- labels and table names
def test_window_tables_are_separate_from_the_tables_the_app_reads_and_rows_say_what_they_are():
    names = {wa.PREDICTIONS_TABLE, wa.FORECAST_TABLE, wa.SCORED_TABLE}
    assert names == {"window_predictions", "window_demand_forecast", "window_predictions_scored"}
    assert not names & {"predictions", "demand_forecast", "predictions_scored", "irregularity_flags", "ops_briefings"}
    assert wa.RUN_KIND == "window_replay_live_asof" and "replay" in wa.RUN_KIND


def test_a_tie_is_broken_by_the_snapshot_time_not_by_the_predicted_value():
    early = scored().iloc[[1]].assign(actual_eta_min=22.0, predicted_eta_min=99.0, snapshot_ts=pd.Timestamp("2026-12-31 20:00"))
    late = scored().iloc[[1]].assign(actual_eta_min=18.0, predicted_eta_min=1.0, snapshot_ts=pd.Timestamp("2026-12-31 20:04"))
    out = wa.pick_one_per_landing(pd.concat([late, early]), lead_min=20.0)         # late is listed first and has the smaller prediction
    assert len(out) == 1 and out.iloc[0]["snapshot_ts"] == pd.Timestamp("2026-12-31 20:00")


def test_distance_cuts_put_exactly_25_and_60_nm_in_the_nearer_cut():
    df = pd.DataFrame({"error_min": [0.0] * 4, "halfwidth_min": 2.0, "dist_to_apt_nm": [25.0, 25.1, 60.0, 60.1]})
    cuts = {c["cut"]: c["n"] for c in wa.coverage_summary(df, min_n=1)["by_distance"]}
    assert cuts == {"<= 25 nm": 1, "25-60 nm": 2, "> 60 nm": 1}
