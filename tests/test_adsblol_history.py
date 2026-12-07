"""scripts/adsblol_history.py: trace → per-minute snapshots (pure functions and the tar reader)."""

from __future__ import annotations

import gzip
import io
import json
import sys
import tarfile
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import adsblol_history as h  # noqa: E402

APT = (33.6407, -84.4277, 100.0)
DAY = date(2025, 2, 1)
T0 = datetime(2025, 2, 1, tzinfo=timezone.utc).timestamp()


def _doc(points, icao="abc123"):
    return {"icao": icao, "r": "N1", "t": "A321", "timestamp": T0, "trace": points}


def _pt(dt, lat=33.7, lon=-84.4, alt=5000, info=None, baro=-700):
    return [dt, lat, lon, alt, 200.0, 90.0, 0, baro, info, "adsb_icao", 5200, -650]


def test_latest_point_of_a_minute_wins_and_the_snapshot_is_at_its_end():
    minutes = h.collect([_doc([_pt(10, alt=6000), _pt(50, alt=5500)])], DAY, *APT)
    assert list(minutes) == [int(T0) + 60]
    rep = minutes[int(T0) + 60]["abc123"]
    assert rep["alt_baro"] == 5500 and rep["seen_pos"] == 10.0
    assert rep["baro_rate"] == -700 and rep["alt_geom"] == 5200 and rep["geom_rate"] == -650


def test_sparse_info_is_carried_forward_and_ground_is_kept():
    pts = [_pt(10, info={"flight": "DAL1 ", "squawk": "1200"}), _pt(70, alt="ground", baro=None)]
    reps = h.collect([_doc(pts)], DAY, *APT)
    second = reps[int(T0) + 120]["abc123"]
    assert second["flight"] == "DAL1 " and second["squawk"] == "1200"
    assert second["alt_baro"] == "ground" and "baro_rate" not in second      # missing stays missing


def test_points_outside_the_radius_or_the_day_are_dropped():
    pts = [_pt(10, lat=40.0), _pt(-120), _pt(86400 + 120)]
    assert h.collect([_doc(pts)], DAY, *APT) == {}


def test_envelope_matches_the_backfill_format():
    env = h.envelope(int(T0) + 60, [{"hex": "a"}], "KATL", *APT[:2], 100.0, DAY)
    assert env["now"] == (int(T0) + 60) * 1000 and env["total"] == 1
    assert set(env["capture"]) >= {"apt_icao", "apt_lat", "apt_lon", "radius_nm", "source"}
    assert env["capture"]["source"] == "backfill_adsblol"


def test_split_tar_parts_are_read_as_one_stream_and_files_are_written(tmp_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        data = gzip.compress(json.dumps(_doc([_pt(10), _pt(86390)])).encode())
        info = tarfile.TarInfo("./traces/23/trace_full_abc123.json")
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    raw = buf.getvalue()
    parts = [tmp_path / "day.tar.aa", tmp_path / "day.tar.ab"]
    parts[0].write_bytes(raw[:700])
    parts[1].write_bytes(raw[700:])
    minutes = h.collect(h.traces(parts), DAY, *APT)
    assert h.write_day(minutes, tmp_path / "out", DAY, "KATL", *APT) == 2
    names = sorted(p.relative_to(tmp_path / "out").as_posix() for p in (tmp_path / "out").rglob("*.json"))
    assert names == ["dt=2025-02-01/hh=00/20250201_0001.json", "dt=2025-02-01/hh=23/20250202_0000.json"]
