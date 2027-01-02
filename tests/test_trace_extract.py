"""Extract KATL-area positions from readsb trace dumps (docs/DATA_INGEST_STRATEGY_2027-01.md, route D). Pure logic. Written before the code."""
import datetime as dt
import gzip
import io
import json
import tarfile

import numpy as np
import pandas as pd
import pytest

from lib import trace_extract as te

APT = (33.6407, -84.4277)
T0 = 1_765_000_000.0                      # an arbitrary whole-second epoch (2025-12-06)


def pt(secs, lat=33.7, lon=-84.4, alt=5000, gs=200.0, trk=90.0, flags=0, vr=-600, det=None):
    return [secs, lat, lon, alt, gs, trk, flags, vr, det, "adsb_icao", None, None, None, None]


def trace(points, icao="abc123", r="N123AB", t="B738", ts=T0):
    return {"icao": icao, "r": r, "t": t, "timestamp": ts, "trace": points}


M = (int(T0) // 60 + 1) * 60                                    # a whole minute (epoch seconds) just after T0


def at(*offsets_and_kw):
    """A trace whose points sit at the given offsets (seconds) from the whole minute M; each item is an offset or (offset, kwargs)."""
    pts = []
    for it in offsets_and_kw:
        off, kw = (it, {}) if not isinstance(it, tuple) else it
        pts.append(pt(M + off - (M - 1000), **{"lat": 33.7, "lon": -84.4, **kw}))
    return trace(pts, ts=M - 1000)


# ----------------------------------------------------------------------------------------------- geometry parity with the pipeline
def test_numpy_geometry_matches_the_pipelines_spark_expressions(spark):
    from pyspark.sql import functions as F
    from lib import geometry as g
    rng = np.random.default_rng(3)
    lat, lon = rng.uniform(25, 42, 40), rng.uniform(-95, -75, 40)
    track = rng.uniform(0, 360, 40)
    df = spark.createDataFrame(pd.DataFrame({"lat": lat, "lon": lon, "track": track}))
    out = df.select(g.haversine_nm("lat", "lon", F.lit(APT[0]), F.lit(APT[1])).alias("d"), g.initial_bearing_deg("lat", "lon", F.lit(APT[0]), F.lit(APT[1])).alias("b"),
                    g.angular_diff_deg("track", g.initial_bearing_deg("lat", "lon", F.lit(APT[0]), F.lit(APT[1]))).alias("e")).toPandas()
    assert np.allclose(te.haversine_nm(lat, lon, *APT), out["d"], atol=1e-6)
    assert np.allclose(te.bearing_deg(lat, lon, *APT), out["b"], atol=1e-6)
    assert np.allclose(te.ang_diff(track, te.bearing_deg(lat, lon, *APT)), out["e"], atol=1e-6)


def test_the_airport_is_zero_nm_away_and_a_known_distance_is_right():
    assert te.haversine_nm(np.array([APT[0]]), np.array([APT[1]]), *APT)[0] == pytest.approx(0.0, abs=1e-9)
    assert te.haversine_nm(np.array([APT[0] + 1.0]), np.array([APT[1]]), *APT)[0] == pytest.approx(60.0, abs=0.2)      # one degree of latitude is about 60 nm


# ------------------------------------------------------------------------------------------------------------------- parsing
def test_parse_handles_ground_null_altitude_short_entries_and_the_geometric_rate_flag():
    tr = trace([pt(0, 33.7, -84.4, alt="ground", gs=5.0, vr=None), pt(10, 33.7, -84.4, alt=None), [20, 33.7, -84.4, 3000, 150.0, 90.0, 4, -700, None],
                pt(30, 33.7, -84.4, alt=2000, flags=4, vr=-500)])
    p = te.parse_trace(tr)
    assert p["alt_ft"][0] == 0.0 and np.isnan(p["alt_ft"][1]) and p["alt_ft"][2] == 3000 and p["alt_ft"][3] == 2000
    assert p["t"][0] == T0 and p["t"][3] == T0 + 30
    assert np.isnan(p["alt_geom_ft"][2])                                           # a short entry has no geometric altitude
    assert list(p["rate_is_geom"]) == [False, False, True, True]
    assert np.isnan(p["baro_rate"][3]) and p["geom_rate"][3] == -500               # flag 4: the value is geometric, so the baro rate is missing
    assert p["baro_rate"][0] != p["baro_rate"][0]                                  # a null rate stays missing


def test_an_empty_or_malformed_trace_parses_to_nothing_without_raising():
    assert te.parse_trace({"icao": "x", "timestamp": T0, "trace": []}) is None
    assert te.parse_trace({"icao": "x"}) is None
    assert te.parse_trace({"icao": "x", "timestamp": T0, "trace": [[1, 2]]}) is None


# ---------------------------------------------------------------------------------------------------------------- resampling
def test_each_minute_takes_the_last_position_at_or_before_it_and_only_if_it_is_fresh():
    tr = at((-55, {"lat": 33.70}), (-35, {"lat": 33.71}), (140, {"lat": 33.72}))
    rows = te.resample_near(te.parse_trace(tr), APT, radius_nm=120.0)
    got = dict(zip(rows["epoch"], rows["lat"]))
    assert got == {M: 33.71, M + 180: 33.72}                                       # M: the 35 s old point (not the 55 s old one); +60 and +120: too stale; +180: the point from 40 s ago
    assert all(e % 60 == 0 for e in rows["epoch"])


def test_a_position_outside_the_radius_gives_no_row_and_a_far_trace_is_skipped_quickly():
    far = trace([pt(i * 30, 40.0, -80.0) for i in range(10)])                    # about 500 nm away
    assert te.resample_near(te.parse_trace(far), APT, 120.0) is None
    assert te.is_near(te.parse_trace(far), APT, 250.0) is False
    close = trace([pt(i * 30, 33.7, -84.4) for i in range(10)])
    assert te.is_near(te.parse_trace(close), APT, 250.0) is True


def test_a_gap_longer_than_a_minute_leaves_no_rows_inside_it():
    rows = te.resample_near(te.parse_trace(at(-10, 390)), APT, 120.0)
    assert sorted(rows["epoch"]) == [M, M + 420]                                   # silent from +50 s to +390 s: nothing in between; the age of exactly 60 s would still count


def test_a_point_exactly_sixty_seconds_old_is_still_fresh_and_sixty_one_is_not():
    # a point ON a minute gives a row at that minute (age 0) and at the next one if it is still 60 s old
    assert list(te.resample_near(te.parse_trace(at(-60)), APT, 120.0)["epoch"]) == [M - 60, M]
    assert list(te.resample_near(te.parse_trace(at(-61)), APT, 120.0)["epoch"]) == [M - 60]


# ------------------------------------------------------------------------------------------------------------ silver columns
def test_silver_rows_have_the_pipelines_derived_columns_and_rules():
    det = {"flight": "DAL123  ", "nav_altitude_mcp": 10000, "squawk": "1200", "emergency": "none"}
    tr = at((-30, {"lat": 33.80, "alt": 4000, "gs": 210.0, "trk": 180.0, "vr": -900, "det": det}), (30, {"lat": 33.76, "alt": 3500, "gs": 205.0, "trk": 180.0, "vr": -850}))
    df = te.silver_rows(te.parse_trace(tr), APT, 120.0)
    r = df[df["snapshot_ts"] == pd.Timestamp(M, unit="s")].iloc[0]
    assert r["icao"] == "abc123" and r["callsign"] == "DAL123" and r["ac_type"] == "B738" and r["registration"] == "N123AB"
    assert r["alt_ft"] == 4000 and r["gs_kt"] == 210.0 and r["vertical_rate_fpm"] == -900 and r["vertical_rate_src"] == "baro"
    assert r["sel_altitude_ft"] == 10000 and r["squawk"] == "1200" and r["emergency"] == "none" and bool(r["has_position"]) and r["apt_icao"] == "KATL"
    assert r["phase"] == "descent" and not r["is_grounded"]
    assert r["dist_to_apt_nm"] == pytest.approx(float(te.haversine_nm(np.array([33.80]), np.array([-84.40]), *APT)[0]))
    assert r["heading_err_deg"] == pytest.approx(float(te.ang_diff(np.array([180.0]), te.bearing_deg(np.array([33.80]), np.array([-84.40]), *APT))[0]))
    assert df["source"].iloc[0] == "adsblol_archive"


def test_details_are_carried_forward_until_they_change():
    tr = at((-90, {"det": {"flight": "AAL1 ", "nav_altitude_mcp": 8000, "squawk": "1000"}}), -30,
            (30, {"det": {"flight": "AAL1 ", "nav_altitude_mcp": 5000, "squawk": "7700", "emergency": "general"}}), 90)
    df = te.silver_rows(te.parse_trace(tr), APT, 120.0).set_index("snapshot_ts")
    t = lambda k: pd.Timestamp(M + k, unit="s")
    assert df.loc[t(0), "sel_altitude_ft"] == 8000 and df.loc[t(0), "callsign"] == "AAL1" and df.loc[t(0), "emergency"] == "none"          # carried from 90 s earlier
    assert df.loc[t(60), "sel_altitude_ft"] == 5000 and df.loc[t(60), "emergency"] == "general" and df.loc[t(60), "squawk"] == "7700"
    assert df.loc[t(120), "squawk"] == "7700"                                                                                              # still carried


def test_grounded_and_phase_rules_match_silver():
    cases = [("ground", 5.0, -100, "ground", True), (0, 30.0, None, "ground", True), (20000, 450.0, 0, "cruise", False), (9000, 300.0, 0, "level", False),
             (9000, 300.0, 1200, "climb", False), (9000, 300.0, None, "unknown", False)]
    for alt, gs, vr, phase, grounded in cases:
        row = te.silver_rows(te.parse_trace(at((-10, {"alt": alt, "gs": gs, "vr": vr}))), APT, 120.0).iloc[0]
        assert row["phase"] == phase and bool(row["is_grounded"]) is grounded, (alt, gs, vr)


# ------------------------------------------------------------------------------------------------------ the far ring
def test_far_ring_counts_aircraft_per_minute_by_ring_and_those_heading_toward_the_airport():
    lat_far = APT[0] + 2.5                                                       # about 150 nm north of the airport
    toward = {**at((-10, {"lat": lat_far, "lon": APT[1], "trk": 180.0})), "icao": "t1"}      # heading south: toward KATL
    away = {**at((-10, {"lat": lat_far, "lon": APT[1], "trk": 0.0})), "icao": "t2"}          # heading north: away
    near = {**at((-10, {"lat": APT[0] + 0.5, "lon": APT[1], "trk": 180.0})), "icao": "t3"}   # 30 nm: not in a far ring
    acc = te.FarRingCounts(APT)
    for tr in (toward, away, near):
        acc.add(te.parse_trace(tr))
    df = acc.frame()
    row = df[(df["minute"] == pd.Timestamp(M, unit="s")) & (df["ring"] == "120-180")].iloc[0]
    assert row["n_aircraft"] == 2 and row["n_toward"] == 1
    assert (df["ring"] == "120-180").any() and not ((df["ring"] != "120-180") & (df["n_aircraft"] > 0)).any()


# ------------------------------------------------------------------------------------------ reading a split tar of gz traces
def make_split_tar(tmp_path, traces):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for i, tr in enumerate(traces):
            data = gzip.compress(json.dumps(tr).encode())
            ti = tarfile.TarInfo(f"traces/{i:02x}/trace_full_{tr['icao']}.json"); ti.size = len(data); tf.addfile(ti, io.BytesIO(data))
        for name in ("heatmap/0.bin.ttf", "traces/00/other_file.json", "traces/00/trace_full_dir.json.bak"):
            junk = b"not a trace"; ti = tarfile.TarInfo(name); ti.size = len(junk); tf.addfile(ti, io.BytesIO(junk))
    raw = buf.getvalue(); cut = len(raw) // 3
    (tmp_path / "d.tar.aa").write_bytes(raw[:cut]); (tmp_path / "d.tar.ab").write_bytes(raw[cut:])
    return [tmp_path / "d.tar.aa", tmp_path / "d.tar.ab"]


def test_the_split_tar_is_read_as_one_stream_and_only_trace_files_are_returned(tmp_path):
    trs = [{**at(-10), "icao": "aaa111"}, {**at((-10, {"lat": 40.0, "lon": -80.0})), "icao": "bbb222"}]
    names = [n for n, _ in te.iter_trace_members(make_split_tar(tmp_path, trs))]
    assert names == ["traces/00/trace_full_aaa111.json", "traces/01/trace_full_bbb222.json"]


def test_process_member_returns_rows_for_a_near_aircraft_and_nothing_for_a_far_one():
    near = gzip.compress(json.dumps({**at(-10), "icao": "aaa111"}).encode())
    far = gzip.compress(json.dumps({**at((-10, {"lat": 40.0, "lon": -80.0})), "icao": "bbb222"}).encode())
    out_n = te.process_member(("x", near), APT, 120.0, 250.0)
    out_f = te.process_member(("y", far), APT, 120.0, 250.0)
    assert len(out_n["rows"]) >= 1 and out_n["far"] is None
    assert out_f["rows"] is None and out_f["far"] is None
    assert te.process_member(("z", b"garbage"), APT, 120.0, 250.0) == {"rows": None, "far": None, "error": True}


def test_an_unknown_altitude_string_is_missing_not_zero():
    p = te.parse_trace(trace([pt(0, alt="ground"), pt(10, alt="banana"), pt(20, alt="GROUND")]))
    assert p["alt_ft"][0] == 0.0 and np.isnan(p["alt_ft"][1]) and p["alt_ft"][2] == 0.0


def test_ring_edges_are_half_open_low_edge_in_high_edge_out(monkeypatch):
    p = te.parse_trace(at(-10, 50, 110, 170))                                    # four minutes of positions; distances are injected below
    monkeypatch.setattr(te, "haversine_nm", lambda lat, lon, *a: np.array([120.0, 180.0, 119.999, 400.0][: len(np.atleast_1d(lat))]))
    ep, ring, _ = te.far_points(p, APT)
    labels = dict(zip(range(len(ring)), ring))
    assert labels == {0: "120-180", 1: "180-250"}                                # 119.999 and 400.0 belong to no ring; 120 is in, 180 moves to the next ring


# ----------------------------------------------------------------------------------------------------- the lean storage profile
def _row(dist, phase, err=10.0, **kw):
    return {"snapshot_ts": pd.Timestamp("2026-12-01"), "icao": "a", "ac_type": "B738", "lat": 33.7, "lon": -84.4, "alt_ft": 5000.0, "gs_kt": 250.0, "track_deg": 90.0,
            "vertical_rate_fpm": -500.0, "sel_altitude_ft": 3000.0, "dist_to_apt_nm": dist, "heading_err_deg": err, "phase": phase, "is_grounded": phase == "ground",
            "callsign": "X", "registration": "R", "squawk": "1", "source": "adsblol_archive", **kw}


def test_lean_keeps_near_rows_except_cruise_and_only_inbound_descending_or_level_rows_beyond_60nm():
    df = pd.DataFrame([_row(30, "descent"), _row(30, "cruise"), _row(30, "ground"), _row(60, "climb"),           # kept, dropped, kept, kept (60 is near)
                       _row(61, "descent", err=60), _row(61, "descent", err=61), _row(90, "level", err=0), _row(90, "climb", err=0),   # kept, dropped (not inbound), kept, dropped (climb)
                       _row(90, "ground", err=0), _row(119, "cruise", err=0)])                                                     # dropped, dropped
    out = te.lean_positions(df)
    assert list(out.index) == [0, 2, 3, 4, 6]


def test_lean_drops_identifying_and_unused_columns_but_keeps_the_source_flag_and_feature_columns():
    out = te.lean_positions(pd.DataFrame([_row(30, "descent")]))
    assert {"snapshot_ts", "icao", "lat", "lon", "alt_ft", "gs_kt", "track_deg", "vertical_rate_fpm", "dist_to_apt_nm", "heading_err_deg", "phase", "is_grounded", "source"} <= set(out.columns)
    assert not ({"registration", "callsign", "squawk"} & set(out.columns))


def test_lean_of_an_empty_frame_is_empty():
    assert len(te.lean_positions(pd.DataFrame())) == 0
