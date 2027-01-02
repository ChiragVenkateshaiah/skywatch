"""Daily ingest of adsb.lol history days into Unity Catalog (newest first, idempotent, capped).

    python3 -I scripts/ingest_adsblol_daily.py [--days-per-run 7] [--latest YYYY-MM-DD] [--earliest YYYY-MM-DD] [--cap-gb 3.0] [--budget-min 50]

Each run: stop if skywatch.adsblol is at the storage cap; read the loaded days from day_manifest; list the days the adsb.lol history
repositories offer (git tags); take the newest unloaded ones; for each: download (prod, or staging if prod is much smaller), extract
(scripts/extract_adsblol_day.py), lean + load (scripts/load_adsblol_days.py), delete the raw files. No workspace job is started: only file
and SQL-statement calls. Data: adsb.lol (ODbL). Contains information from adsb.lol.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

CLI = "/opt/dbcli/databricks"
PY = sys.executable
HERE = Path(__file__).resolve().parent
MIN_ARCHIVE_BYTES = 0.5e9
TAG_RE = re.compile(r"^v(\d{4})\.(\d{2})\.(\d{2})-planes-readsb-(prod|staging)-0$")


def tags_to_days(tags):
    out: dict[dt.date, set[str]] = {}
    for t in tags:
        m = TAG_RE.match(t)
        if m:
            out.setdefault(dt.date(int(m[1]), int(m[2]), int(m[3])), set()).add(m[4])
    return out


def pick_days(avail, loaded, n, latest, earliest):
    days = [d for d, v in avail.items() if v & {"prod", "staging"} and d not in loaded and earliest <= d <= latest]
    return sorted(days, reverse=True)[:n]


def choose_variant(sizes: dict):
    """prod unless it is much smaller than staging (prod was down that day); None if nothing reaches the floor."""
    ok = {k: v for k, v in sizes.items() if v >= MIN_ARCHIVE_BYTES}
    if not ok:
        return None
    best = max(ok, key=ok.get)
    return "prod" if "prod" in ok and ok["prod"] >= 0.8 * ok[best] else best


def cap_reached(bytes_used: float, cap_gb: float) -> bool:
    return bytes_used >= cap_gb * 1e9


# ------------------------------------------------------------------------------------------------------------------ I/O
def sql(stmt, wh):
    r = json.loads(subprocess.run([CLI, "api", "post", "/api/2.0/sql/statements", "--json", json.dumps({"warehouse_id": wh, "statement": stmt, "wait_timeout": "50s"})], capture_output=True, text=True).stdout)
    if r["status"]["state"] != "SUCCEEDED":
        raise RuntimeError(r["status"])
    return (r.get("result") or {}).get("data_array") or []


def warehouse_id():
    r = json.loads(subprocess.run([CLI, "api", "get", "/api/2.0/sql/warehouses"], capture_output=True, text=True).stdout)
    whs = r.get("warehouses") or []
    if not whs:
        sys.exit("no SQL warehouse found")
    return sorted(whs, key=lambda w: w.get("state") != "RUNNING")[0]["id"]


def used_bytes(wh):
    total = 0
    for t in ("positions_1m", "far_ring_1m", "day_manifest"):
        try:
            rows = subprocess.run([CLI, "api", "post", "/api/2.0/sql/statements", "--json", json.dumps({"warehouse_id": wh, "statement": f"DESCRIBE DETAIL skywatch.adsblol.{t}", "wait_timeout": "50s"})], capture_output=True, text=True).stdout
            r = json.loads(rows)
            cols = [c["name"] for c in r["manifest"]["schema"]["columns"]]
            total += int(dict(zip(cols, r["result"]["data_array"][0]))["sizeInBytes"])
        except (KeyError, IndexError, ValueError):
            pass
    return total


def offered_days(earliest, latest):
    avail: dict[dt.date, set[str]] = {}
    for y in range(earliest.year, latest.year + 1):
        r = subprocess.run(["git", "ls-remote", "--tags", f"https://github.com/adsblol/globe_history_{y}"], capture_output=True, text=True)
        tags = [ln.split("refs/tags/")[1] for ln in r.stdout.splitlines() if "refs/tags/" in ln and not ln.endswith("^{}")]
        for d, v in tags_to_days(tags).items():
            avail.setdefault(d, set()).update(v)
    return avail


def parse_head(text: str):
    """(final status, size in bytes) from the output of `curl -sIL` (redirects and a proxy CONNECT line included)."""
    status = re.findall(r"^HTTP/\S+ (\d+)", text, re.M)
    lengths = [int(x) for x in re.findall(r"^content-length:\s*(\d+)", text, re.I | re.M)]
    return (int(status[-1]) if status else 0), (lengths[-1] if lengths else 0)


def head_sizes(day, variants):
    sizes = {}
    for v in variants:
        tot = 0
        for part in ("aa", "ab", "ac", "ad"):
            u = f"https://github.com/adsblol/globe_history_{day.year}/releases/download/v{day:%Y.%m.%d}-planes-readsb-{v}-0/v{day:%Y.%m.%d}-planes-readsb-{v}-0.tar.{part}"
            status, n = parse_head(subprocess.run(["curl", "-sIL", "--max-time", "40", u], capture_output=True, text=True).stdout)
            if status != 200:
                break
            tot += n
        sizes[v] = tot
    return sizes


def download(day, variant, work: Path):
    d = work / f"{day:%Y.%m.%d}"
    d.mkdir(parents=True, exist_ok=True)
    for part in ("aa", "ab", "ac", "ad"):
        name = f"v{day:%Y.%m.%d}-planes-readsb-{variant}-0.tar.{part}"
        u = f"https://github.com/adsblol/globe_history_{day.year}/releases/download/v{day:%Y.%m.%d}-planes-readsb-{variant}-0/{name}"
        r = subprocess.run(["curl", "-sSL", "--retry", "3", "-C", "-", "-o", str(d / name), u], capture_output=True, text=True)
        if r.returncode or (d / name).stat().st_size < 1000:
            (d / name).unlink(missing_ok=True)
            break
    return d


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days-per-run", type=int, default=7)
    ap.add_argument("--latest", default="2026-11-30")
    ap.add_argument("--earliest", default="2025-10-01")
    ap.add_argument("--cap-gb", type=float, default=3.0)
    ap.add_argument("--budget-min", type=float, default=50.0)
    ap.add_argument("--work", default="/home/user/adsblol_work")
    ap.add_argument("--out", default="/home/user/adsblol_out_daily")
    a = ap.parse_args(argv)
    t0 = time.time()
    latest, earliest = dt.date.fromisoformat(a.latest), dt.date.fromisoformat(a.earliest)
    wh = warehouse_id()
    used = used_bytes(wh)
    print(f"storage used in skywatch.adsblol: {used / 1e6:.0f} MB (cap {a.cap_gb} GB)")
    if cap_reached(used, a.cap_gb):
        print(json.dumps({"status": "CAP_REACHED", "used_mb": round(used / 1e6)}))
        return
    loaded = {dt.date.fromisoformat(r[0]) for r in sql("SELECT CAST(day AS STRING) FROM skywatch.adsblol.day_manifest", wh)}
    todo = pick_days(offered_days(earliest, latest), loaded, a.days_per_run, latest, earliest)
    if not todo:
        print(json.dumps({"status": "NOTHING_LEFT", "loaded_days": len(loaded)}))
        return
    done, failed = [], []
    for day in todo:
        if time.time() - t0 > a.budget_min * 60:
            print("time budget reached; remaining days wait for the next run")
            break
        try:
            variant = choose_variant(head_sizes(day, ["prod", "staging"]))
            if variant is None:
                failed.append((str(day), "no archive reaches 0.5 GB")); continue
            d = download(day, variant, Path(a.work))
            ex = subprocess.run([PY, "-I", str(HERE / "extract_adsblol_day.py"), "--day", f"{day:%Y.%m.%d}", "--src", str(d), "--out", a.out, "--variant", variant], capture_output=True, text=True)
            if ex.returncode:
                failed.append((str(day), "extract: " + ex.stderr[-200:])); continue
            ld = subprocess.run([PY, "-I", str(HERE / "load_adsblol_days.py"), "--out", a.out, "--days", f"{day:%Y.%m.%d}", "--warehouse-id", wh], capture_output=True, text=True)
            if ld.returncode:
                failed.append((str(day), "load: " + (ld.stderr or ld.stdout)[-200:])); continue
            done.append(str(day))
        finally:
            shutil.rmtree(Path(a.work) / f"{day:%Y.%m.%d}", ignore_errors=True)
            shutil.rmtree(Path(a.out) / f"{day:%Y.%m.%d}", ignore_errors=True)
    print(json.dumps({"status": "OK" if not failed else "PARTIAL", "loaded": done, "failed": failed, "used_mb_before": round(used / 1e6), "minutes": round((time.time() - t0) / 60, 1)}))


if __name__ == "__main__":
    main()
