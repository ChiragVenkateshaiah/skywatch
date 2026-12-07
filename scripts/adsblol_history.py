#!/usr/bin/env python3
"""Convert an adsb.lol **daily** history release into the same per-minute snapshot files that
`backfill_local.py` writes — run OFF Databricks. This gives access to *any* day (the ADS-B
Exchange archive has only the 1st of each month), e.g. to pick foggy days from the METAR history.

    python scripts/adsblol_history.py --dates 2025-02-01 --tar-dir ~/data/adsblol_hist \\
        --out ~/data/skywatch_adsblol

Source: github.com/adsblol/globe_history_<year> (ODbL / CC0; keep the attribution). One release
per day, ~2 GB in parts. Each part is downloaded (resumable: a complete file is not fetched
again), the tar is read **in memory** (nothing is extracted), and for each minute the latest
position of each aircraft within the radius is written as
`<out>/backfill_adsblol/dt=YYYY-MM-DD/hh=HH/YYYYMMDD_HHMM.json`.

Do not mix this source with the ADS-B Exchange archive inside one experiment: coverage differs
(about 90 % of airborne rows and 81 % below 10,000 ft on 2025-02-01, docs/WEATHER_PLAN.md).
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import tarfile
import time
from collections.abc import Iterable, Iterator
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backfill_local import haversine_nm  # noqa: E402

UA = "skywatch-portfolio/0.1 (+https://github.com/ChiragVenkateshaiah/skywatch)"
# per-report fields that the readsb trace carries in its sparse "aircraft" object
INFO_KEYS = ("type", "flight", "squawk", "emergency", "category", "nav_altitude_mcp", "nav_heading",
             "nic", "rc", "version")


def parse_trace(doc: dict, apt_lat: float, apt_lon: float, radius_nm: float) -> Iterator[tuple[int, dict]]:
    """Yield (minute_epoch_s, report) for the points of one aircraft inside the radius.

    Trace point: [dt_s, lat, lon, alt_baro|"ground", gs, track, flags, baro_rate, info|None,
    source, alt_geom, geom_rate, ...]. `info` (callsign, squawk, ...) appears only now and then, so
    the last seen value is carried forward. A point belongs to the minute that ends after it."""
    base, info = doc["timestamp"], {}
    for p in doc.get("trace", []):
        if len(p) > 8 and p[8]:
            info.update({k: p[8][k] for k in INFO_KEYS if k in p[8]})
        lat, lon = p[1], p[2]
        if lat is None or lon is None or abs(lat - apt_lat) > radius_nm / 55 or abs(lon - apt_lon) > radius_nm / 40:
            continue
        if haversine_nm(lat, lon, apt_lat, apt_lon) > radius_nm:
            continue
        ts = base + p[0]
        minute = (int(ts) // 60 + 1) * 60
        rep = {"hex": doc["icao"], "r": doc.get("r"), "t": doc.get("t"), "lat": lat, "lon": lon,
               "alt_baro": p[3], "gs": p[4], "track": p[5], "seen_pos": round(minute - ts, 1),
               "seen": round(minute - ts, 1), **info}
        if len(p) > 7 and p[7] is not None:
            rep["baro_rate"] = p[7]
        if len(p) > 10 and p[10] is not None:
            rep["alt_geom"] = p[10]
        if len(p) > 11 and p[11] is not None:
            rep["geom_rate"] = p[11]
        yield minute, {k: v for k, v in rep.items() if v is not None}


def collect(docs: Iterable[dict], day: date, apt_lat: float, apt_lon: float, radius_nm: float) -> dict[int, dict]:
    """{minute: {hex: report}} for the minutes of `day` (00:00 excluded, next 00:00 included, so a
    day has 1440 minutes). Within a minute the latest point of an aircraft wins."""
    start = int(datetime(day.year, day.month, day.day, tzinfo=timezone.utc).timestamp())
    minutes: dict[int, dict] = {}
    for doc in docs:
        for minute, rep in parse_trace(doc, apt_lat, apt_lon, radius_nm):
            if not start < minute <= start + 86400:
                continue
            old = minutes.setdefault(minute, {}).get(rep["hex"])
            if old is None or rep["seen_pos"] <= old["seen_pos"]:
                minutes[minute][rep["hex"]] = rep
    return minutes


def envelope(minute: int, reports: list[dict], apt_icao: str, apt_lat: float, apt_lon: float,
             radius_nm: float, day: date) -> dict:
    return {
        "ac": reports, "now": minute * 1000, "total": len(reports),
        "capture": {"apt_icao": apt_icao, "apt_lat": apt_lat, "apt_lon": apt_lon, "radius_nm": radius_nm,
                    "source": "backfill_adsblol", "src_date": day.isoformat(),
                    "backfilled_at": datetime.now(timezone.utc).isoformat()},
    }


class _Chain:
    """The split tar parts read as one stream."""

    def __init__(self, paths: list[Path]):
        self.paths, self.f = list(paths), None

    def read(self, n: int = -1) -> bytes:
        out = b""
        while n < 0 or len(out) < n:
            if self.f is None:
                if not self.paths:
                    break
                self.f = open(self.paths.pop(0), "rb")
            chunk = self.f.read(-1 if n < 0 else n - len(out))
            if not chunk:
                self.f.close()
                self.f = None
                continue
            out += chunk
        return out


def traces(parts: list[Path]) -> Iterator[dict]:
    with tarfile.open(fileobj=_Chain(parts), mode="r|") as tf:
        for m in tf:
            if not m.isfile() or "trace_full_" not in m.name:
                continue
            raw = tf.extractfile(m).read()
            yield json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def download(day: date, tar_dir: Path) -> list[Path]:
    tag = f"v{day.year}.{day.month:02d}.{day.day:02d}-planes-readsb-prod-0"
    api = f"https://api.github.com/repos/adsblol/globe_history_{day.year}/releases/tags/{tag}"
    assets = json.load(urlopen(Request(api, headers={"User-Agent": UA}), timeout=60))["assets"]
    out = []
    dest = tar_dir / day.isoformat()
    dest.mkdir(parents=True, exist_ok=True)
    for a in sorted(assets, key=lambda x: x["name"]):
        p = dest / ("day.tar." + a["name"].rsplit(".", 1)[-1])
        if not (p.exists() and p.stat().st_size == a["size"]):
            tmp = p.with_suffix(p.suffix + ".tmp")
            with urlopen(Request(a["browser_download_url"], headers={"User-Agent": UA}), timeout=120) as r, open(tmp, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            if tmp.stat().st_size != a["size"]:
                raise RuntimeError(f"{a['name']}: got {tmp.stat().st_size} bytes, expected {a['size']}")
            tmp.rename(p)
        out.append(p)
    return out


def write_day(minutes: dict[int, dict], root: Path, day: date, apt_icao: str, apt_lat: float,
              apt_lon: float, radius_nm: float) -> int:
    for minute, reps in minutes.items():
        t = datetime.fromtimestamp(minute, timezone.utc)
        # the day's last minute (next 00:00) stays in this day's folder
        hh = "23" if t.date() != day else f"{t.hour:02d}"
        path = root / f"dt={day.isoformat()}" / f"hh={hh}" / f"{t:%Y%m%d_%H%M}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(envelope(minute, list(reps.values()), apt_icao, apt_lat, apt_lon,
                                           radius_nm, day), separators=(",", ":")))
        tmp.rename(path)
    return len(minutes)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dates", required=True, help="comma-separated YYYY-MM-DD")
    ap.add_argument("--tar-dir", type=Path, required=True, help="where the downloaded parts go")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--radius-nm", type=float, default=100.0)
    ap.add_argument("--apt-lat", type=float, default=33.6407)
    ap.add_argument("--apt-lon", type=float, default=-84.4277)
    ap.add_argument("--apt-icao", default="KATL")
    ap.add_argument("--delete-tar", action="store_true", help="delete the parts after a day converts")
    a = ap.parse_args()
    for text in a.dates.split(","):
        day, t0 = date.fromisoformat(text.strip()), time.time()
        try:
            parts = download(day, a.tar_dir)
        except Exception as e:  # noqa: BLE001 — a missing release must not stop the other days
            print(f"{day}: SKIPPED ({e})", flush=True)
            continue
        minutes = collect(traces(parts), day, a.apt_lat, a.apt_lon, a.radius_nm)
        n = write_day(minutes, a.out / "backfill_adsblol", day, a.apt_icao, a.apt_lat, a.apt_lon, a.radius_nm)
        rows = sum(len(v) for v in minutes.values())
        print(f"{day}: {n} snapshot files, {rows:,} reports, {time.time() - t0:.0f} s", flush=True)
        if a.delete_tar:
            for p in parts:
                p.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main())
