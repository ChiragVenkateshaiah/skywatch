"""Pure view helpers for the dashboard (docs/APP_UX_PLAN.md). No Streamlit, no Spark: tested here, copied into app/lib by scripts/sync_app_lib.py."""
from __future__ import annotations

import html
import math

import pandas as pd

from lib import range_text

LIVE_MAX_MIN = 20          # the header dot's existing thresholds: green up to 20 min, yellow up to 2 h, red beyond
DELAYED_MAX_MIN = 120
TABLE_COLUMNS = ["Callsign", "Type", "Distance (nm)", "ETA (range)"]


def freshness(age_min) -> dict:
    if age_min is None or (isinstance(age_min, float) and math.isnan(age_min)):
        return {"state": "none", "dot": "🔴"}
    if age_min <= LIVE_MAX_MIN:
        return {"state": "live", "dot": "🟢"}
    if age_min <= DELAYED_MAX_MIN:
        return {"state": "delayed", "dot": "🟡"}
    return {"state": "stale", "dot": "🔴"}


def banner(state: str, as_of_text, span_text) -> str | None:
    """A banner for data that is stale or missing; None when the data is live or only slightly delayed."""
    if state == "none":
        return "No data has been scored yet. Nothing below describes the airport."
    if state == "stale":
        return (f"Showing a stored picture from {as_of_text} UTC, {span_text} old. It is not live traffic: the numbers, the map and the "
                "briefing describe that moment.")
    return None


def briefing_note(state: str) -> str | None:
    return "This briefing describes the stored picture above, not live traffic." if state == "stale" else None


def arrivals_table(preds: pd.DataFrame, n: int = 15) -> pd.DataFrame:
    """The n soonest arrivals as plain rows: the same text the map tooltip shows, so the range is readable without hovering."""
    if preds is None or len(preds) == 0:
        return pd.DataFrame(columns=TABLE_COLUMNS)
    t = preds.sort_values("predicted_eta_min").head(n)
    call = t["callsign"].where(t["callsign"].notna() & (t["callsign"].astype(str).str.strip() != ""), t["icao"])
    out = pd.DataFrame({
        "Callsign": call.to_numpy(),
        "Type": t["ac_type"].fillna("?").to_numpy(),
        "Distance (nm)": t["dist_to_apt_nm"].round(1).to_numpy(),
        "ETA (range)": [range_text.eta_text(e, lo, hi) for e, lo, hi in zip(t["predicted_eta_min"], t["eta_lo_min"], t["eta_hi_min"])],
    })
    return out.reset_index(drop=True)


_LABEL = {"coverage": "Live range check", "coverage_replay": "Replay range check"}


def health_lines(rows: list[dict]) -> list[dict]:
    """One line per check (the latest overall `coverage` and `coverage_replay` row). Insufficient data is shown as unknown, never as OK."""
    best: dict[str, dict] = {}
    for r in rows:
        missing = {"checked_at", "check_type", "metric_name", "severity", "detail"} - set(r)
        if missing:
            raise KeyError(f"model_health row without {sorted(missing)}")
        ct, metric, at = r["check_type"], r["metric_name"], r["checked_at"]
        if ct in _LABEL and metric == "coverage" and (ct not in best or str(at) > str(best[ct]["checked_at"])):
            best[ct] = r
    if not best:
        return [{"text": "No range check has run yet.", "level": "unknown"}]
    out = []
    for ct in ("coverage", "coverage_replay"):
        if ct not in best:
            continue
        r = best[ct]
        sev = r["severity"]
        if sev == "insufficient_data":
            out.append({"text": f"{_LABEL[ct]}: not enough scored predictions yet ({r['detail']}).", "level": "unknown"})
        else:
            level = "ok" if sev == "none" else "warn"
            suffix = " This is a replay of stored data, not live traffic." if ct == "coverage_replay" else ""
            out.append({"text": f"{_LABEL[ct]}: {r['detail']}.{suffix}", "level": level})
    return out


def kpi_html(label: str, value: str, sub: str | None = None, hint: str | None = None) -> str:
    """One KPI card as HTML. Everything is escaped, so a label or a value can never inject markup. `hint` is the hover text."""
    esc = lambda t: html.escape(str(t), quote=True)   # noqa: E731
    title = f' title="{esc(hint)}"' if hint else ""
    subline = f'<div class="sw-kpi-sub">{esc(sub)}</div>' if sub else ""
    return f'<div class="sw-kpi"{title}><div class="sw-kpi-label">{esc(label)}</div><div class="sw-kpi-value">{esc(value)}</div>{subline}</div>'


# ---- redesign helpers (docs/APP_REDESIGN_PLAN.md, stage 1) -----------------------------------------------------------------------
LEVELS = ("ok", "warn", "bad", "info", "neutral")


def _esc(t) -> str:
    return html.escape(str(t), quote=True)


def chip_html(text: str, level: str = "neutral", title: str | None = None) -> str:
    if level not in LEVELS:
        raise ValueError(f"chip level must be one of {LEVELS}, got {level!r}")
    t = f' title="{_esc(title)}"' if title else ""
    return f'<span class="sw-chip sw-chip-{level}"{t}>{_esc(text)}</span>'


def header_html(title: str, subtitle: str | None = None, chips: list | None = None) -> str:
    sub = f'<div class="sw-sub">{_esc(subtitle)}</div>' if subtitle else ""
    row = f'<div class="sw-chips">{"".join(chip_html(t, lv) for t, lv in chips)}</div>' if chips else ""
    return f'<div class="sw-header"><div class="sw-title">{_esc(title)}</div>{sub}{row}</div>'


def section_html(title: str, sub: str | None = None) -> str:
    s = f'<div class="sw-section-sub">{_esc(sub)}</div>' if sub else ""
    return f'<div class="sw-section"><div class="sw-section-title">{_esc(title)}</div>{s}</div>'


def bin_risk(mean: float, q90: float, capacity: float) -> str:
    """The same rule as skywatch.genie.capacity_risk: OVER when the predicted mean is above capacity, AT_RISK when only the upper end is."""
    if mean > capacity:
        return "OVER"
    return "AT_RISK" if q90 > capacity else "OK"


_RISK_TEXT = {"OK": "🟢 OK", "OVER": "🔴 OVER", "AT_RISK": "🟠 AT RISK"}


def forecast_table(fc: pd.DataFrame, aar_per_hour: float) -> pd.DataFrame:
    """One row per 15-minute bin: the prediction, its q10 to q90 range, the capacity (AAR / 4) and the risk against it."""
    if not aar_per_hour > 0:
        raise ValueError(f"AAR must be positive, got {aar_per_hour}")
    cap = aar_per_hour / 4.0
    cols = ["Bin start (UTC)", "Predicted", "Range (q10–q90)", "Capacity", "Risk"]
    if fc is None or len(fc) == 0:
        return pd.DataFrame(columns=cols)
    rows = [(f"{r.bin_start_ts:%H:%M}", round(float(r.predicted_mean), 1), f"{r.predicted_q10:.0f}–{r.predicted_q90:.0f}", round(cap, 1),
             _RISK_TEXT[bin_risk(float(r.predicted_mean), float(r.predicted_q90), cap)]) for r in fc.itertuples()]
    return pd.DataFrame(rows, columns=cols)


def watch_items(preds: pd.DataFrame, fc: pd.DataFrame, flags: pd.DataFrame, aar_per_hour: float, state: str) -> list[dict]:
    """The few lines a manager should read first: data state, the next landing, capacity over the forecast, and Model 3 flags."""
    out: list[dict] = []
    if state == "none":
        out.append({"level": "bad", "text": "No data has been scored yet: nothing below describes the airport."})
    elif state == "stale":
        out.append({"level": "warn", "text": "This is a stored picture, not live traffic. Read every number as of its timestamp."})
    if preds is not None and len(preds):
        r = preds.sort_values("predicted_eta_min").iloc[0]
        who = r["callsign"] if isinstance(r["callsign"], str) and r["callsign"].strip() else r["icao"]
        out.append({"level": "info", "text": f"Next landing: {who} in {range_text.eta_text(r['predicted_eta_min'], r['eta_lo_min'], r['eta_hi_min'])}."})
    if fc is not None and len(fc):
        cap = aar_per_hour / 4.0
        risk = [bin_risk(float(m), float(q), cap) for m, q in zip(fc["predicted_mean"], fc["predicted_q90"])]
        n, total = len(risk), len(risk)
        over, at = risk.count("OVER"), risk.count("AT_RISK")
        if over:
            first = fc["bin_start_ts"].iloc[risk.index("OVER")]
            out.append({"level": "bad", "text": f"Forecast is over capacity in {over} of {n} bins, first at {first:%H:%M} UTC."})
        elif at:
            out.append({"level": "warn", "text": f"Only the upper end of the forecast is over capacity ({at} of {total} bins); the prediction itself stays below."})
        else:
            out.append({"level": "ok", "text": f"Forecast stays below capacity (peak {float(fc['predicted_mean'].max()):.1f} of {cap:.1f} per 15 min)."})
    if flags is not None and len(flags):
        out.append({"level": "bad", "text": f"{len(flags)} aircraft flagged by the rules (emergency, go-around or holding)."})
    else:
        out.append({"level": "ok", "text": "No emergency, go-around or holding flags."})
    return out


def watch_html(items: list[dict]) -> str:
    """The 'what to watch' list: one row per item, a coloured dot for its level, the text escaped."""
    rows = "".join(f'<div class="sw-watch-row sw-watch-{i["level"]}"><span class="sw-dot"></span><span>{_esc(i["text"])}</span></div>'
                   for i in items if i["level"] in LEVELS)
    return f'<div class="sw-watch">{rows}</div>'
