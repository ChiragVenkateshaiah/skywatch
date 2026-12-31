"""SQL-warehouse access for the Arrival Manager app.

Free Edition has no model-serving endpoints, so every panel reads Delta tables that
the batch scoring jobs (`score_eta.py`, `score_demand.py`) write. Queries go through
the SQL Statement Execution API using the app service principal's injected
credentials — no PAT, no connection string.
"""

from __future__ import annotations

import os

import pandas as pd
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementParameterListItem, StatementState

WAREHOUSE_ID = os.environ["SKYWATCH_WAREHOUSE_ID"]
CATALOG = os.environ.get("SKYWATCH_CATALOG", "skywatch")
SCHEMA = os.environ.get("SKYWATCH_SCHEMA", "stream")

_w = WorkspaceClient()

# Statement Execution returns every value as a string; coerce by the manifest's
# column type so downstream charting / arithmetic just works.
_NUMERIC = {"INT", "SHORT", "LONG", "BYTE", "FLOAT", "DOUBLE", "DECIMAL"}
_TEMPORAL = {"TIMESTAMP", "TIMESTAMP_NTZ", "DATE"}


def _execute(sql: str, params: dict | None = None):
    """Statement Execution API call; `params` become named parameter markers (`:name`), so
    free text such as a chat question is never pasted into the SQL."""
    resp = _w.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID,
        statement=sql,
        catalog=CATALOG,
        schema=SCHEMA,
        wait_timeout="50s",
        parameters=[StatementParameterListItem(name=k, value=None if v is None else str(v))
                    for k, v in (params or {}).items()] or None,
    )
    state = resp.status.state
    if state != StatementState.SUCCEEDED:
        err = getattr(resp.status, "error", None)
        raise RuntimeError(f"query failed ({state}): {getattr(err, 'message', err)}")
    return resp


def execute(sql: str, params: dict | None = None) -> None:
    """A statement with no result worth reading (INSERT / UPDATE)."""
    _execute(sql, params)


def query_raw(sql: str) -> tuple[list[str], list[list]]:
    """Column names + rows exactly as the warehouse returns them (strings) — what the chat's
    tools hand the model, and what its grounding check compares against."""
    resp = _execute(sql)
    names = [c.name for c in (resp.manifest.schema.columns or [])] if resp.manifest else []
    return names, (resp.result.data_array if resp.result else None) or []


def query(sql: str) -> pd.DataFrame:
    """Run `sql` on the configured warehouse and return a typed DataFrame."""
    resp = _execute(sql)

    columns = resp.manifest.schema.columns or []
    names = [c.name for c in columns]
    rows = (resp.result.data_array if resp.result else None) or []
    df = pd.DataFrame(rows, columns=names)

    for col in columns:
        t = (col.type_name.value if hasattr(col.type_name, "value") else str(col.type_name)).upper()
        if t in _NUMERIC:
            df[col.name] = pd.to_numeric(df[col.name], errors="coerce")
        elif t in _TEMPORAL:
            df[col.name] = pd.to_datetime(df[col.name], errors="coerce", utc=True)
        elif t == "BOOLEAN":
            df[col.name] = df[col.name].map({"true": True, "false": False})
    return df


# the model's 18 features (order matters for pred_contrib); phase is categorical.
# Keep in sync with src/eta_features.py:ETA_FEATURES / PHASE_CATEGORIES.
ETA_FEATURES = [
    "dist_to_apt_nm", "heading_err_deg", "bearing_sin", "bearing_cos", "alt_ft", "gs_kt",
    "vrate_fpm", "closure_kt", "closure_geom_kt", "turn_rate_dps", "sel_altitude_ft",
    "airport_inbound_count", "hour_sin", "hour_cos", "dow_sin", "dow_cos", "is_heavy", "phase",
]
PHASE_CATEGORIES = ["ground", "climb", "descent", "cruise", "level", "unknown"]


def latest_predictions() -> pd.DataFrame:
    """Most recent Model 1 scoring run — one row per currently-inbound aircraft,
    with lat/lon (for the map) and the full feature vector (for click-to-predict)."""
    def sql(range_cols: str) -> str:
        cols = ("callsign, ac_type, icao, lat, lon, "
                "predicted_eta_min, predicted_touchdown_ts, snapshot_ts, scored_at, model_version, "
                + range_cols + ", ".join(ETA_FEATURES))
        return f"""
        SELECT {cols}
        FROM predictions
        WHERE scored_at = (SELECT max(scored_at) FROM predictions)
        ORDER BY predicted_touchdown_ts
        """

    try:
        return query(sql("eta_lo_min, eta_hi_min, halfwidth_min, "))
    except RuntimeError as e:
        # only a table written before the range existed (e.g. staging) gets plain ETAs, no range;
        # any other failure (warehouse down, timeout) is raised, not retried
        if "eta_lo_min" not in str(e):
            raise
        df = query(sql(""))
        for c in ("eta_lo_min", "eta_hi_min", "halfwidth_min"):
            df[c] = float("nan")
        return df


def latest_demand_forecast() -> pd.DataFrame:
    """Most recent Model 2 scoring run — the next horizon of 15-min arrival bins."""
    return query(
        """
        SELECT bin_start_ts, horizon_step, arrivals_so_far,
               predicted_q10, predicted_q50, predicted_q90, predicted_mean,
               model_version, scored_at
        FROM demand_forecast
        WHERE scored_at = (SELECT max(scored_at) FROM demand_forecast)
        ORDER BY horizon_step
        """
    )


def latest_irregularity_flags(apt_icao: str) -> pd.DataFrame:
    """Model 3 (rule-based) — aircraft flagged holding / go-around / emergency in the last run."""
    return query(
        f"""
        SELECT kind, severity, callsign, ac_type, icao, lat, lon,
               dist_to_apt_nm, alt_ft, gs_kt, detail, snapshot_ts, scored_at
        FROM irregularity_flags
        WHERE apt_icao = '{apt_icao}'
          AND scored_at = (SELECT max(scored_at) FROM irregularity_flags WHERE apt_icao = '{apt_icao}')
        ORDER BY severity DESC, dist_to_apt_nm
        """
    )


def latest_briefing(apt_icao: str) -> pd.DataFrame:
    """Newest LLM ops briefing (src/brief_ops.py) — one row: the text, which path wrote it
    (`llm` / `template`), and the data-age columns the panel renders itself."""
    return query(
        f"""
        SELECT generated_at, briefing, source, endpoint, check_reasons, facts_json,
               data_as_of, max_age_min, source_skew_min, stale
        FROM ops_briefings
        WHERE apt_icao = '{apt_icao}'
        ORDER BY generated_at DESC
        LIMIT 1
        """
    )


def latest_health() -> list[dict] | None:
    """Latest overall range-check rows from `<catalog>.ml.model_health`. None when the table cannot be read (the App's service principal may
    not have SELECT on it yet): the dashboard then says so instead of failing."""
    try:
        df = query(f"SELECT checked_at, check_type, metric_name, value, severity, detail FROM {CATALOG}.ml.model_health "
                   "WHERE check_type IN ('coverage', 'coverage_replay') AND metric_name = 'coverage' "
                   "ORDER BY checked_at DESC LIMIT 6")
    except Exception:  # noqa: BLE001 - permission or missing table: show 'not readable', never crash the page
        return None
    return df.astype(object).where(df.notna(), None).to_dict("records")


def _read_or_none(sql: str) -> list[dict] | None:
    """Rows of an optional ML table as dicts; None when it cannot be read (no SELECT yet, or not created): the page then says 'not readable'."""
    try:
        df = query(sql)
    except Exception:  # noqa: BLE001 - permission or missing table: never crash the page
        return None
    return df.astype(object).where(df.notna(), None).to_dict("records")


def model_card_rows() -> list[dict] | None:
    return _read_or_none(f"SELECT * FROM {CATALOG}.ml.model_card")


def promotion_history() -> list[dict] | None:
    return _read_or_none(f"SELECT audited_at, challenger_version, champion_version_before, gate_verdict, applied, reasons "
                         f"FROM {CATALOG}.ml.promotion_audit ORDER BY audited_at DESC LIMIT 20")


def range_widths() -> list[dict] | None:
    return _read_or_none(f"SELECT model_version, halfwidth_min, target_coverage, check_coverage, check_days, source, created_at "
                         f"FROM {CATALOG}.ml.eta_interval ORDER BY model_version DESC")


def coverage_history() -> list[dict] | None:
    return _read_or_none(f"SELECT checked_at, check_type, value, severity, detail FROM {CATALOG}.ml.model_health "
                         "WHERE metric_name = 'coverage' ORDER BY checked_at DESC LIMIT 12")
