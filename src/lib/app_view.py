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
