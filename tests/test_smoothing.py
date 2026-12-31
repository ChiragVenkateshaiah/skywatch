"""Causal trailing-window smoothing for Model 1 (docs/SMOOTHING_PLAN.md, step 2). Written before the code."""
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from lib import smoothing as sm
from lib.experiments import spec

ROOT = Path(__file__).resolve().parents[1]
T0 = dt.datetime(2026, 12, 1, 12, 0, 0)


def ts(s):
    return T0 + dt.timedelta(seconds=s)


def frame(rows):
    """rows: (seg, seconds, gs, vrate, closure, turn) -> the columns gold_arrival_tracks has."""
    return pd.DataFrame([{"seg_id": a, "snapshot_ts": ts(b), "gs_kt": c, "vrate_fpm": d, "closure_kt": e,
                          "turn_rate_dps": f} for a, b, c, d, e, f in rows])


def same(a, b):
    """Equal up to the last digits of a float sum (the reference sums over different array shapes), NaN equal to NaN."""
    return a.shape == b.shape and np.allclose(a.to_numpy(dtype=float), b.to_numpy(dtype=float), equal_nan=True, rtol=1e-12, atol=1e-9)


def brute(df, window_s, col):
    """The definition, written the slow obvious way: mean of non-null same-segment values with t in (t_i - W, t_i]."""
    out = []
    for i, r in df.iterrows():
        sel = df[(df.seg_id == r.seg_id) & (df.snapshot_ts > r.snapshot_ts - dt.timedelta(seconds=window_s))
                 & (df.snapshot_ts <= r.snapshot_ts)][col].dropna()
        out.append(sel.mean() if len(sel) else np.nan)
    return np.array(out, dtype=float)


# ------------------------------------------------------------------------------------------------ names
def test_the_eight_column_names_are_exactly_the_plans():
    assert sm.smoothed_columns(180) == ["gs_sm180_kt", "vrate_sm180_fpm", "closure_sm180_kt", "turn_rate_sm180_dps"]
    assert sm.smoothed_columns(300) == ["gs_sm300_kt", "vrate_sm300_fpm", "closure_sm300_kt", "turn_rate_sm300_dps"]
    assert len(sm.SMOOTH_COLUMNS) == 8 and sm.SMOOTH_COLUMNS == set(sm.smoothed_columns(180) + sm.smoothed_columns(300))


def test_window_of_reads_the_window_back_from_a_column_name():
    assert sm.window_of("gs_sm180_kt") == 180 and sm.window_of("turn_rate_sm300_dps") == 300
    assert sm.windows_needed(["gs_sm180_kt", "vrate_sm180_fpm", "gs_sm300_kt"]) == {180, 300}
    assert sm.windows_needed([]) == set()
    with pytest.raises(ValueError):
        sm.window_of("gs_kt")


def test_an_unknown_window_is_refused():
    for w in (0, -60, 120):
        with pytest.raises(ValueError):
            sm.smoothed_columns(w)


# --------------------------------------------------------------------------------------- reference values
def one_segment():
    return frame([("A", 0, 100, 0, 10, 1), ("A", 60, 110, -100, 20, 2), ("A", 120, 120, -200, 30, 3),
                  ("A", 180, 130, -300, 40, 4), ("A", 240, 140, -400, 50, 5)])


def test_known_values_and_the_lower_boundary_is_open():
    out = sm.smooth_reference(one_segment(), 180)
    assert list(out["gs_sm180_kt"]) == [100, 105, 110, 120, 130]
    # t=180: window (0, 180] holds t=60, 120, 180; the report exactly 180 s earlier (t=0) is OUT
    assert out["gs_sm180_kt"].iloc[3] == pytest.approx(120.0)
    assert list(sm.smooth_reference(one_segment(), 300)["gs_sm300_kt"]) == [100, 105, 110, 115, 120]


def test_the_current_report_is_included_and_a_lone_report_equals_itself():
    out = sm.smooth_reference(frame([("A", 0, 123, 5, 6, 7)]), 180)
    assert out.iloc[0].tolist() == [123, 5, 6, 7]


def test_nulls_are_ignored_and_all_null_gives_nan():
    df = frame([("A", 0, 100, None, None, None), ("A", 60, 110, -100, 20, 2), ("A", 120, 120, None, None, None)])
    out = sm.smooth_reference(df, 180)
    assert out["closure_sm180_kt"].iloc[0] != out["closure_sm180_kt"].iloc[0]      # NaN: nothing to average yet
    assert out["closure_sm180_kt"].iloc[1] == 20 and out["closure_sm180_kt"].iloc[2] == 20
    assert out["gs_sm180_kt"].iloc[2] == pytest.approx(110.0)


def test_segments_never_mix_and_row_order_does_not_matter():
    df = frame([("A", 0, 100, 0, 0, 0), ("B", 0, 500, 0, 0, 0), ("A", 60, 110, 0, 0, 0), ("B", 60, 600, 0, 0, 0)])
    shuffled = df.sample(frac=1, random_state=3)
    a, b = sm.smooth_reference(df, 180), sm.smooth_reference(shuffled, 180).loc[df.index]
    assert list(a["gs_sm180_kt"]) == [100, 500, 105, 550] and same(a, b)


def test_a_zone_aware_timestamp_is_refused():
    df = one_segment()
    df["snapshot_ts"] = df["snapshot_ts"].dt.tz_localize("UTC")
    with pytest.raises(ValueError, match="naive"):
        sm.smooth_reference(df, 180)


def test_cadence_15s_and_60s_both_give_the_plain_mean_of_whatever_is_in_the_window():
    rows = [("A", 15 * i, 100 + i, 0, 10 + i, 0) for i in range(40)]
    df = frame(rows)
    out = sm.smooth_reference(df, 180)
    assert np.allclose(out["gs_sm180_kt"], brute(df, 180, "gs_kt"))
    assert out["gs_sm180_kt"].iloc[30] == pytest.approx(np.mean([100 + i for i in range(19, 31)]))   # 12 reports in (270, 450]
    df60 = frame([("A", 60 * i, 100 + i, 0, 10 + i, 0) for i in range(10)])
    assert np.allclose(sm.smooth_reference(df60, 180)["gs_sm180_kt"], brute(df60, 180, "gs_kt"))   # 3 reports


# ------------------------------------------------------------------------------------------- causality
def messy():
    rng = np.random.default_rng(7)
    rows = []
    for seg in "ABC":
        t = 0
        for _ in range(25):
            t += int(rng.choice([15, 30, 60]))
            rows.append((seg, t, float(rng.normal(120, 10)), float(rng.normal(-600, 50)),
                         None if rng.random() < 0.2 else float(rng.normal(150, 20)), float(rng.normal(0, 1))))
    return frame(rows)


@pytest.mark.parametrize("w", [180, 300])
def test_changing_any_later_report_never_changes_an_earlier_value(w):
    df = messy()
    base = sm.smooth_reference(df, w)
    for seg in "ABC":
        s = df[df.seg_id == seg]
        for cut in (5, 12, 20):
            t_cut = s.snapshot_ts.iloc[cut]
            later = (df.seg_id == seg) & (df.snapshot_ts > t_cut)
            bumped = df.copy()
            bumped.loc[later, ["gs_kt", "vrate_fpm", "closure_kt", "turn_rate_dps"]] = 9999.0
            got = sm.smooth_reference(bumped, w)
            earlier = (df.seg_id == seg) & (df.snapshot_ts <= t_cut)
            assert same(got[earlier], base[earlier]), (seg, cut)
            dropped = sm.smooth_reference(df[~later], w)
            assert same(dropped, base.loc[dropped.index]), (seg, cut)         # deleting the future changes nothing earlier


def test_other_segments_never_change_a_segments_values():
    df = messy()
    base = sm.smooth_reference(df, 180)
    other = df.copy()
    other.loc[other.seg_id == "B", ["gs_kt", "closure_kt"]] = -1.0
    got = sm.smooth_reference(other, 180)
    keep = df.seg_id != "B"
    assert same(got[keep], base[keep])


@pytest.mark.parametrize("w", [180, 300])
def test_reference_matches_the_slow_definition_on_messy_data(w):
    df = messy()
    out = sm.smooth_reference(df, w)
    for key, raw in sm.RAW.items():
        assert np.allclose(out[sm.column(key, w)].to_numpy(dtype=float), brute(df, w, raw), equal_nan=True)


# ---------------------------------------------------------------------------------------------- Spark
def spark_df(spark, pdf):
    """Plain Python values (datetime, float, None): Spark cannot infer a type from pandas Timestamps / NaN objects."""
    rows = []
    for r in pdf.to_dict("records"):
        rows.append({k: (v.to_pydatetime() if isinstance(v, pd.Timestamp) else None if (isinstance(v, float) and v != v) else v)
                     for k, v in r.items()})
    return spark.createDataFrame(rows)


@pytest.mark.parametrize("w", [180, 300])
def test_spark_equals_the_reference(spark, w):
    pdf = messy()
    out = sm.add_smoothed_features(spark_df(spark, pdf), w).toPandas()
    ref = sm.smooth_reference(pdf, w)
    got = out.sort_values(["seg_id", "snapshot_ts"]).reset_index(drop=True)
    exp = pd.concat([pdf, ref], axis=1).sort_values(["seg_id", "snapshot_ts"]).reset_index(drop=True)
    assert len(got) == len(pdf)
    for c in sm.smoothed_columns(w):
        assert np.allclose(got[c].to_numpy(dtype=float), exp[c].to_numpy(dtype=float), equal_nan=True), c


def test_spark_boundary_and_ties_and_input_order(spark):
    pdf = frame([("A", 180, 130, 0, 0, 0), ("A", 0, 100, 0, 0, 0), ("A", 60, 110, 0, 0, 0), ("A", 120, 120, 0, 0, 0),
                 ("A", 120, 140, 0, 0, 0)])                       # two reports at t=120 (a tie) and unsorted input
    out = sm.add_smoothed_features(spark_df(spark, pdf), 180).toPandas().sort_values(["snapshot_ts", "gs_kt"])
    ref = sm.smooth_reference(pdf, 180)
    exp = pd.concat([pdf, ref], axis=1).sort_values(["snapshot_ts", "gs_kt"])
    assert np.allclose(out["gs_sm180_kt"].to_numpy(dtype=float), exp["gs_sm180_kt"].to_numpy(dtype=float))
    at180 = out[out.snapshot_ts == ts(180)]["gs_sm180_kt"].iloc[0]
    assert at180 == pytest.approx(np.mean([110, 120, 140, 130]))   # t=0 is out; both t=120 reports are in


def test_spark_keeps_every_row_and_column_and_casts_decimals(spark):
    from decimal import Decimal

    from pyspark.sql import functions as F
    pdf = one_segment()
    sdf = spark_df(spark, pdf).withColumn("gs_kt", F.col("gs_kt").cast("decimal(9,2)"))
    assert Decimal  # the input column really is decimal
    out = sm.add_smoothed_features(sdf, 180)
    assert out.count() == len(pdf) and set(sm.smoothed_columns(180)) <= set(out.columns) and set(sdf.columns) <= set(out.columns)
    assert dict(out.dtypes)["gs_sm180_kt"] == "double"


def test_spark_later_reports_never_change_earlier_values(spark):
    df = messy()
    base = sm.add_smoothed_features(spark_df(spark, df), 180).toPandas()
    t_cut = df[df.seg_id == "A"].snapshot_ts.iloc[10]
    bumped = df.copy()
    bumped.loc[(bumped.seg_id == "A") & (bumped.snapshot_ts > t_cut), ["gs_kt", "closure_kt"]] = 9999.0
    got = sm.add_smoothed_features(spark_df(spark, bumped), 180).toPandas()
    key = ["seg_id", "snapshot_ts"]
    a = base[(base.seg_id == "A") & (base.snapshot_ts <= t_cut)].sort_values(key)
    b = got[(got.seg_id == "A") & (got.snapshot_ts <= t_cut)].sort_values(key)
    assert np.allclose(a["gs_sm180_kt"].to_numpy(dtype=float), b["gs_sm180_kt"].to_numpy(dtype=float))


# ---------------------------------------------------------------------------------- spec and runner wiring
def test_the_spec_loader_knows_the_columns_and_the_draft_loads():
    e = spec.load(ROOT / "experiments" / "m1_smoothing.yml")
    assert e.needs_smoothing() and e.smoothing_windows() == {180, 300} and not e.needs_weather()
    assert e.arms["S180"] == sm.smoothed_columns(180) and e.arms["S300"] == sm.smoothed_columns(300)


def test_existing_specs_do_not_ask_for_smoothing():
    for f in (ROOT / "experiments").glob("*.yml"):
        if f.name == "m1_smoothing.yml":
            continue                                     # the one spec that asks for smoothing, on purpose
        if "\narms:" in f.read_text():
            e = spec.load(f)
            assert not e.needs_smoothing() and e.smoothing_windows() == set(), f.name


def test_the_runner_smooths_before_it_filters_and_only_when_asked():
    src = (ROOT / "src" / "run_experiment.py").read_text()
    assert "exp.smoothing_windows()" in src and "smoothing.add_smoothed_features" in src
    i_smooth = src.index("smoothing.add_smoothed_features")
    i_filter = src.index(".where(F.col(TARGET).between(0.5, 40))")
    assert i_smooth < i_filter, "smoothing must see the whole segment: the 0.5-40 min, speed and null filters come after it"
    assert src.index(".join(confirmed") < i_smooth
    assert "for w in sorted(exp.smoothing_windows())" in src                  # nothing is added for specs that do not ask


def test_the_runner_carries_the_smoothed_columns_into_the_training_frame():
    src = (ROOT / "src" / "run_experiment.py").read_text()
    assert "*ETA_FEATURES, *SMOOTH_COLS)" in src                 # without it the arm's columns never reach pandas
    assert "SMOOTH_COLS = sorted({c for cols in exp.arms.values() for c in cols if c in smoothing.SMOOTH_COLUMNS})" in src
