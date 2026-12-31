"""Pure view helpers for the dashboard (docs/APP_UX_PLAN.md). No Streamlit, no Spark: tested here, copied into app/lib by scripts/sync_app_lib.py."""
from __future__ import annotations

import html
from decimal import ROUND_HALF_UP, Decimal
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


# ---- stage 2: the Model performance page ------------------------------------------------------------------------------------------
_ORDER = {"champion": 0, "challenger": 1}


def _f(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def model_cards(rows) -> list[dict]:
    """Cards for the model card section, champion first. The improvement is against the distance / speed baseline, one decimal."""
    out = []
    for r in sorted(rows or [], key=lambda r: _ORDER.get(r.get("alias"), 9)):
        mae, base = _f(r.get("test_mae_min")), _f(r.get("baseline_mae_min"))
        imp = round(100 * (base - mae) / base, 1) if mae is not None and base else None
        out.append({"alias": r.get("alias"), "version": int(r["model_version"]), "test_mae": mae, "baseline": base, "improvement_pct": imp,
                    "gate_verdict": r.get("gate_verdict"), "day_filter": r.get("day_filter"), "test_date": r.get("test_date"),
                    "published_at": r.get("published_at")})
    return out


HISTORY_COLUMNS = ["When (UTC)", "Challenger", "Champion before", "Verdict", "Applied", "Reason"]


def history_table(rows, n: int = 8) -> pd.DataFrame:
    """The promotion gate's audit rows, newest first, with readable verdicts and a short reason."""
    rows = sorted(rows or [], key=lambda r: str(r.get("audited_at")), reverse=True)[:n]
    out = []
    for r in rows:
        reason = str(r.get("reasons") or "")
        reason = reason if len(reason) <= 160 else reason[:159] + "…"
        applied = "yes" if str(r.get("applied")).lower() == "true" else "no"
        verdict = {"PASS": "✅ PASS", "HOLD": "⛔ HOLD"}.get(str(r.get("gate_verdict")), str(r.get("gate_verdict")))
        out.append((str(r["audited_at"])[:16].replace("T", " "), f"v{int(r['challenger_version'])}", f"v{int(r['champion_version_before'])}",
                    verdict, applied, reason))
    return pd.DataFrame(out, columns=HISTORY_COLUMNS)


RANGE_COLUMNS = ["Model", "Half-width (min)", "Target", "Check coverage", "Check days", "Source", "Stored (UTC)"]


def _pct(v) -> str:
    x = _f(v)
    return "—" if x is None else f"{100 * x:.1f} %"


def range_table(rows) -> pd.DataFrame:
    out = []
    for r in sorted(rows or [], key=lambda r: int(r["model_version"]), reverse=True):
        days = [d for d in str(r.get("check_days") or "").split(",") if d]
        target = _f(r.get("target_coverage"))
        out.append((f"v{int(r['model_version'])}", float(Decimal(str(r["halfwidth_min"])).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)), "—" if target is None else f"{100 * target:.0f} %",
                    _pct(r.get("check_coverage")), str(len(days)), str(r.get("source") or "—"), str(r.get("created_at") or "—")[:10]))
    return pd.DataFrame(out, columns=RANGE_COLUMNS)


def range_status(rows, live_version) -> dict:
    """Does the model the App is showing have a stored range width? Without one the App shows plain ETAs."""
    if rows is None:
        return {"level": "info", "text": "The stored range widths are not readable by this App yet (it needs SELECT on eta_interval)."}
    if live_version is None:
        return {"level": "info", "text": "No model version is known for the latest predictions."}
    ok = any(int(r["model_version"]) == int(live_version) and _f(r.get("halfwidth_min")) not in (None, 0.0) and _f(r.get("halfwidth_min")) > 0 for r in rows)
    if ok:
        return {"level": "ok", "text": f"Model v{int(live_version)} has a stored range width, so its predictions show a range."}
    return {"level": "bad", "text": f"Model v{int(live_version)} has no stored range width: the App shows plain ETAs for it until one is written."}


# ---- stage 3: chat upgrades ----------------------------------------------------------------------------------------------------------
_SOURCE_KIND = {"ask_genie": "Genie", "search_docs": "Docs", "explain_eta": "Model explanation"}
MAX_PAST = 12


def source_chips(calls) -> list[dict]:
    """One chip per distinct tool an answer used, in the order first used. A failed call makes its chip bad, even if the same tool worked earlier."""
    order: list[str] = []
    state: dict[str, dict] = {}
    for c in calls or []:
        if c.name not in state:
            order.append(c.name)
            kind = "Live snapshot" if c.prefetched else _SOURCE_KIND.get(c.name, "Data tool")
            state[c.name] = {"text": f"{kind} · {c.name}", "level": "info"}
        if c.error:
            state[c.name] = {"text": f"Failed · {c.name}", "level": "bad"}
    return [state[n] for n in order]


def chips_html(chips: list[dict]) -> str:
    if not chips:
        return ""
    return '<div class="sw-chips sw-chips-tight">' + "".join(chip_html(c["text"], c["level"]) for c in chips) + "</div>"


def transcript_md(entries, airport: str, generated: str) -> str:
    """A conversation as Markdown: each question and answer with its sources, data age and check state. No ids or endpoint names."""
    head = f"# SkyWatch chat transcript\n\n{airport} · exported {generated} UTC · answers are grounded in the tools' data; times are UTC\n"
    if not entries:
        return head + "\nNo questions were asked in this conversation.\n"
    parts = [head]
    for e in entries:
        t = e["turn"]
        chips = source_chips(t.calls)
        age = f" · data as of {str(e['as_of'])[:10]} {str(e['as_of'])[11:16]} UTC" if e.get("as_of") else ""
        check = "checked against the tool results" if t.source == "llm" else "not a checked answer: the tool results were shown instead"
        parts.append(f"\n**Q:** {t.question}\n\n{t.answer}\n\n_Sources: {', '.join(c['text'] for c in chips) or 'none'}{age} · {check}_\n")
    return "".join(parts)


def transcript_filename(airport: str, generated: str) -> str:
    safe = "".join(ch for ch in airport if ch.isalnum()) or "airport"
    stamp = generated.replace(" ", "_").replace(":", "").replace("-", "-")
    return f"skywatch_chat_{safe}_{stamp}.md"


def conversation_title(question) -> str:
    q = (question or "").strip()
    if not q:
        return "New conversation"
    return q if len(q) <= 48 else q[:47] + "…"


def start_new(past: list, current: list) -> tuple[list, list]:
    """Archive the current conversation (if it has any turns) at the front of the past list, capped, and start an empty one."""
    if not current:
        return list(past), []
    return ([{"title": conversation_title(current[0]["turn"].question), "chat": current}] + list(past))[:MAX_PAST], []


def open_past(past: list, current: list, index: int) -> tuple[list, list]:
    """Make past[index] the current conversation; the one it replaces goes to the archive (so nothing is lost). A bad index changes nothing."""
    if not 0 <= index < len(past):
        return past, current
    opened = past[index]["chat"]
    rest = past[:index] + past[index + 1:]
    return start_new(rest, current)[0], opened
