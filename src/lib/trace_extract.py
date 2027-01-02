"""Extract KATL-area aircraft from readsb trace dumps (adsb.lol daily history) into rows shaped like
the SkyWatch silver layer, plus compact per-minute counts of aircraft in rings beyond the near field.

Pure logic (numpy/pandas), no Spark and no Databricks: the archive is processed off-platform and only
compact tables are uploaded (docs/DATA_INGEST_STRATEGY_2027-01.md, route D).

Trace format: https://github.com/wiedehopf/readsb/blob/dev/README-json.md#trace-jsons
Each trace file holds one aircraft's positions; `timestamp` is the base time and every entry's first
value is seconds after it. Entry layout used here:
[secs, lat, lon, alt (ft | "ground" | null), gs, track, flags, vrate, details | null, type, alt_geom, geom_rate, ias, roll]
flags & 4: the vertical rate is geometric (not barometric).

Resampling: one row per whole minute, taking the last reported position at or before that minute if it is
at most `FRESH_S` (60 s) old. Details (callsign, selected altitude, squawk, ...) only appear in some entries
and are carried forward until a later entry changes them.
"""

from __future__ import annotations

import gzip
import io
import tarfile
from typing import Iterable, Iterator

import numpy as np
import pandas as pd

try:                                                    # orjson is faster; the standard library is enough
    import orjson as _json

    def _loads(b):
        return _json.loads(b)
except ImportError:                                     # pragma: no cover
    import json as _json

    def _loads(b):
        return _json.loads(b)

EARTH_RADIUS_NM = 3440.065                              # same constant as src/lib/geometry.py and the DLT pipeline
FRESH_S = 60.0                                          # a position older than this at the minute is not used
RINGS = ((120.0, 180.0), (180.0, 250.0), (250.0, 400.0))
TOWARD_MAX_ERR_DEG = 45.0                               # "heading toward the airport": track within 45 degrees of the bearing to it
DET_FIELDS = ("flight", "category", "nav_altitude_mcp", "nav_heading", "squawk", "emergency", "nic", "rc")


# ------------------------------------------------------------------------------------------------------------------ geometry
def haversine_nm(lat, lon, lat0, lon0):
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    p1, p2 = np.radians(lat), np.radians(lat0)
    dphi, dlam = np.radians(lat0 - lat), np.radians(lon0 - lon)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dlam / 2) ** 2
    return EARTH_RADIUS_NM * 2 * np.arcsin(np.sqrt(a))


def bearing_deg(lat, lon, lat0, lon0):
    """Initial great-circle bearing from the point to the airport, 0..360 (as `initial_bearing_deg` in the pipeline)."""
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    p1, p2 = np.radians(lat), np.radians(lat0)
    dlam = np.radians(lon0 - lon)
    y = np.sin(dlam) * np.cos(p2)
    x = np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dlam)
    return (np.degrees(np.arctan2(y, x)) + 360) % 360


def ang_diff(a, b):
    d = np.abs((np.asarray(a, float) - np.asarray(b, float)) % 360)
    return np.minimum(d, 360 - d)


# ------------------------------------------------------------------------------------------------------------------- parsing
def _f(x):
    """A number or NaN. Booleans and strings other than numbers are missing."""
    if x is None or isinstance(x, (bool, str)):
        return np.nan
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def _alt(x):
    if isinstance(x, str):
        return 0.0 if x.lower() == "ground" else np.nan
    return _f(x)


def parse_trace(tr: dict):
    """Arrays for one trace, time-sorted; None if it has no usable entries."""
    try:
        base = float(tr["timestamp"])
        entries = tr["trace"]
    except (KeyError, TypeError, ValueError):
        return None
    rows = [e for e in entries if isinstance(e, (list, tuple)) and len(e) >= 8]
    if not rows:
        return None
    n = len(rows)
    t = np.array([base + _f(e[0]) for e in rows])
    flags = np.array([int(_f(e[6])) if e[6] is not None and _f(e[6]) == _f(e[6]) else 0 for e in rows])
    vr = np.array([_f(e[7]) for e in rows])
    geom_flag = (flags & 4) > 0
    col = lambda i: np.array([_f(e[i]) if len(e) > i else np.nan for e in rows])
    geom_rate = np.where(geom_flag, vr, col(11))
    p = {
        "icao": tr.get("icao"), "reg": tr.get("r"), "type": tr.get("t"),
        "t": t, "lat": np.array([_f(e[1]) for e in rows]), "lon": np.array([_f(e[2]) for e in rows]),
        "alt_ft": np.array([_alt(e[3]) for e in rows]), "gs_kt": np.array([_f(e[4]) for e in rows]), "track_deg": np.array([_f(e[5]) for e in rows]),
        "flags": flags, "rate_is_geom": geom_flag, "baro_rate": np.where(geom_flag, np.nan, vr), "geom_rate": geom_rate,
        "alt_geom_ft": col(10), "det": [e[8] if len(e) > 8 and isinstance(e[8], dict) else None for e in rows],
    }
    if n > 1 and np.any(np.diff(t) < 0):                # defensive: resampling needs time order
        order = np.argsort(t, kind="stable")
        for k, v in p.items():
            if k == "det":
                p[k] = [v[i] for i in order]
            elif isinstance(v, np.ndarray):
                p[k] = v[order]
    return p


def quick_near(tr: dict, apt, radius_nm: float) -> bool:
    """Cheap test on the raw trace: does any entry lie within the radius? (Avoids parsing most of the world.)"""
    try:
        e = [x for x in tr["trace"] if isinstance(x, (list, tuple)) and len(x) >= 3 and x[1] is not None and x[2] is not None]
    except (KeyError, TypeError):
        return False
    if not e:
        return False
    lat = np.array([float(x[1]) for x in e]); lon = np.array([float(x[2]) for x in e])
    return bool(np.any(haversine_nm(lat, lon, *apt) <= radius_nm))


def is_near(p, apt, radius_nm: float) -> bool:
    if p is None:
        return False
    ok = ~np.isnan(p["lat"]) & ~np.isnan(p["lon"])
    return bool(np.any(haversine_nm(p["lat"][ok], p["lon"][ok], *apt) <= radius_nm)) if ok.any() else False


# ---------------------------------------------------------------------------------------------------------------- resampling
def _grid(p):
    """(epoch, idx) for every whole minute that has a fresh position; None if none."""
    t = p["t"]
    e0 = int(np.ceil(t[0] / 60.0) * 60)
    e1 = int(np.floor((t[-1] + FRESH_S) / 60.0) * 60)
    if e1 < e0:
        return None
    epochs = np.arange(e0, e1 + 1, 60, dtype=np.int64)
    idx = np.searchsorted(t, epochs, side="right") - 1
    ok = idx >= 0
    age = np.where(ok, epochs - t[np.clip(idx, 0, None)], np.inf)
    ok &= age <= FRESH_S
    ok &= ~np.isnan(p["lat"][np.clip(idx, 0, None)]) & ~np.isnan(p["lon"][np.clip(idx, 0, None)])
    if not ok.any():
        return None
    return epochs[ok], idx[ok]


def resample_near(p, apt, radius_nm: float):
    """Per-minute rows within `radius_nm` of the airport, as a dict of arrays; None if there are none."""
    if p is None:
        return None
    g = _grid(p)
    if g is None:
        return None
    epochs, idx = g
    lat, lon = p["lat"][idx], p["lon"][idx]
    near = haversine_nm(lat, lon, *apt) <= radius_nm
    if not near.any():
        return None
    e, i = epochs[near], idx[near]
    return {"epoch": e, "idx": i, "lat": p["lat"][i], "lon": p["lon"][i], "alt_ft": p["alt_ft"][i], "gs_kt": p["gs_kt"][i], "track_deg": p["track_deg"][i]}


# --------------------------------------------------------------------------------------------------------------- silver rows
def _carried(p):
    out = {}
    for f in DET_FIELDS:
        with pd.option_context("future.no_silent_downcasting", True):
            out[f] = pd.Series([d.get(f) if d else None for d in p["det"]], dtype="object").ffill().to_numpy()
    return out


def silver_rows(p, apt, radius_nm: float, apt_icao: str = "KATL", source: str = "adsblol_archive") -> pd.DataFrame:
    """Rows with the silver layer's columns and rules (src/pipeline_medallion.py), one per aircraft per minute."""
    r = resample_near(p, apt, radius_nm)
    if r is None:
        return pd.DataFrame()
    i = r["idx"]
    c = _carried(p)
    take = lambda name: c[name][i]
    num = lambda name: pd.to_numeric(pd.Series(take(name)), errors="coerce").to_numpy(float)
    alt, gs = r["alt_ft"], r["gs_kt"]
    baro, geom = p["baro_rate"][i], p["geom_rate"][i]
    vrate = np.where(~np.isnan(baro), baro, geom)
    grounded = (alt <= 0) & (np.where(np.isnan(gs), 0.0, gs) < 50)
    have_v = ~np.isnan(vrate)
    phase = np.select([grounded, vrate > 400, vrate < -400, alt >= 18000, have_v], ["ground", "climb", "descent", "cruise", "level"], default="unknown")
    dist = haversine_nm(r["lat"], r["lon"], *apt)
    brg = bearing_deg(r["lat"], r["lon"], *apt)
    err = np.where(~np.isnan(r["track_deg"]), ang_diff(r["track_deg"], brg), np.nan)
    callsign = pd.Series(take("flight"), dtype="object").map(lambda x: x.strip() if isinstance(x, str) else None).to_numpy()
    emergency = pd.Series(take("emergency"), dtype="object").map(lambda x: x if isinstance(x, str) and x else "none").to_numpy()
    df = pd.DataFrame({
        "snapshot_ts": pd.to_datetime(r["epoch"], unit="s"), "apt_icao": apt_icao, "icao": p["icao"], "callsign": callsign,
        "registration": p["reg"], "ac_type": p["type"], "category": pd.Series(take("category"), dtype="object").to_numpy(),
        "lat": r["lat"], "lon": r["lon"], "alt_ft": alt, "alt_geom_ft": p["alt_geom_ft"][i], "gs_kt": gs, "track_deg": r["track_deg"],
        "baro_rate_fpm": baro, "geom_rate_fpm": geom, "sel_altitude_ft": num("nav_altitude_mcp"), "sel_heading_deg": num("nav_heading"),
        "squawk": pd.Series(take("squawk"), dtype="object").to_numpy(), "emergency": emergency, "nic": num("nic"), "rc": num("rc"),
        "has_position": True, "dist_to_apt_nm": dist, "bearing_to_apt": brg, "heading_err_deg": err,
        "vertical_rate_fpm": vrate, "vertical_rate_src": np.where(~np.isnan(baro), "baro", np.where(~np.isnan(geom), "geom", None)),
        "is_grounded": grounded, "phase": phase, "source": source, "radius_nm": radius_nm,
    })
    return df


# ------------------------------------------------------------------------------------------------------------- lean profile
LEAN_COLS = ("snapshot_ts", "icao", "ac_type", "lat", "lon", "alt_ft", "gs_kt", "track_deg", "vertical_rate_fpm", "sel_altitude_ft",
             "dist_to_apt_nm", "heading_err_deg", "phase", "is_grounded", "source")


def lean_positions(df: pd.DataFrame) -> pd.DataFrame:
    """Storage profile for Unity Catalog (about 4 MB a day instead of 13): drop cruise rows; beyond 60 nm keep only rows that head
    toward the airport (within 60 degrees) and are descending or level; drop identifying columns (registration, callsign, squawk)."""
    if len(df) == 0:
        return df
    near = (df["dist_to_apt_nm"] <= 60) & (df["phase"] != "cruise")
    mid = (df["dist_to_apt_nm"] > 60) & (df["heading_err_deg"] <= 60) & df["phase"].isin(["descent", "level"])
    return df.loc[near | mid, list(LEAN_COLS)]


# --------------------------------------------------------------------------------------------------------------------- far ring
def far_points(p, apt):
    """(epoch, ring label, toward flag) arrays for minutes in a far ring; None if none."""
    if p is None:
        return None
    g = _grid(p)
    if g is None:
        return None
    epochs, idx = g
    lat, lon, trk = p["lat"][idx], p["lon"][idx], p["track_deg"][idx]
    dist = haversine_nm(lat, lon, *apt)
    toward = ~np.isnan(trk) & (ang_diff(trk, bearing_deg(lat, lon, *apt)) <= TOWARD_MAX_ERR_DEG)
    labels = np.full(len(epochs), "", dtype=object)
    for lo, hi in RINGS:
        labels[(dist >= lo) & (dist < hi)] = f"{int(lo)}-{int(hi)}"
    k = labels != ""
    if not k.any():
        return None
    return epochs[k], labels[k], toward[k]


class FarRingCounts:
    """Per minute and ring: aircraft seen, and how many head toward the airport."""

    def __init__(self, apt):
        self.apt = apt
        self._parts: list[pd.DataFrame] = []

    def add(self, p) -> None:
        fp = far_points(p, self.apt)
        if fp is not None:
            self.add_points(*fp)

    def add_points(self, epoch, ring, toward) -> None:
        self._parts.append(pd.DataFrame({"minute": pd.to_datetime(np.asarray(epoch), unit="s"), "ring": np.asarray(ring, dtype=object), "toward": np.asarray(toward, bool)}))

    def frame(self) -> pd.DataFrame:
        if not self._parts:
            return pd.DataFrame(columns=["minute", "ring", "n_aircraft", "n_toward"])
        d = pd.concat(self._parts, ignore_index=True)
        g = d.groupby(["minute", "ring"], sort=True).agg(n_aircraft=("toward", "size"), n_toward=("toward", "sum")).reset_index()
        g["n_toward"] = g["n_toward"].astype(int)
        return g


# ------------------------------------------------------------------------------------------------------------ reading the tar
class _Concat(io.RawIOBase):
    """Several files read back to back as one stream (the archive is split into .aa, .ab, ...)."""

    def __init__(self, paths):
        self._paths = list(paths)
        self._i = 0
        self._f = None

    def readable(self):
        return True

    def readinto(self, b):
        while True:
            if self._f is None:
                if self._i >= len(self._paths):
                    return 0
                self._f = open(self._paths[self._i], "rb")
                self._i += 1
            n = self._f.readinto(b)
            if n:
                return n
            self._f.close()
            self._f = None


def iter_trace_members(paths) -> Iterator[tuple[str, bytes]]:
    """(name, raw bytes) of every trace file in the split tar, read as one stream. Other members (heatmaps) are skipped."""
    with tarfile.open(fileobj=io.BufferedReader(_Concat(paths), buffer_size=1 << 20), mode="r|") as tf:
        for m in tf:
            if not m.isfile():
                continue
            base = m.name.rsplit("/", 1)[-1]
            if base.startswith("trace_full_") and base.endswith(".json"):
                f = tf.extractfile(m)
                if f is not None:
                    yield m.name, f.read()


def process_member(member, apt, radius_nm: float, far_nm: float, apt_icao: str = "KATL") -> dict:
    """One trace file -> {"rows": silver rows or None, "far": (epoch, ring, toward) or None}; {"error": True} if unreadable."""
    _, raw = member
    try:
        data = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
        tr = _loads(data)
        if not isinstance(tr, dict):
            raise ValueError("not a trace object")
    except Exception:
        return {"rows": None, "far": None, "error": True}
    if not quick_near(tr, apt, max(far_nm, radius_nm)):
        return {"rows": None, "far": None}
    p = parse_trace(tr)
    if p is None:
        return {"rows": None, "far": None}
    rows = silver_rows(p, apt, radius_nm, apt_icao)
    return {"rows": rows if len(rows) else None, "far": far_points(p, apt)}
