"""M3 Gate B (docs/M3_WARNING_PLAN.md section 5): a replayed overload in a SEPARATE test table, the reviewed alert query on it, one real email.

Nothing here names the real `demand_forecast`. Everything created is called `m3_gate_b_*`, is labelled REPLAY, and is removed by `cleanup_sql`.
The AAR is a lowered replay value, never a claim about KATL. Pure Python: no Spark, no network, no addresses.
"""
from __future__ import annotations

from pathlib import Path

from lib import warning_rule as wr

REPLAY_AAR = 60                       # capacity 15 per 15-minute bin; a lowered, labelled replay value (the real AAR is unknown, plan D1)
LABEL = "REPLAY"
DISPLAY_NAME = "SkyWatch M3 GATE B REPLAY (test, delete after)"
FRESH_MINUTES = 1                     # the view says "scored one minute ago", always, so the 30-minute stale rule cannot fire during the test
EVAL_EVERY_MIN = 5
# The alert's own re-notify setting. Its meaning is unverified: with 1800 s (the old 30-minute reminder) no reminder arrived in Gate B (2026-12-31).
# One day is a conservative bound: whatever it does, it can only send LESS often than the old value, never spam. The design sends one email per warning.
RETRIGGER_SECONDS = 24 * 3600
BINS_TABLE, VIEW = "m3_gate_b_bins", "m3_gate_b_forecast"

_OVERLOAD = [18, 17, 12, 9, 8, 8, 7, 7, 6, 6, 5, 5]      # the first two bins are over capacity 15, so a warning
_QUIET = [5, 5, 4, 4, 4, 3, 3, 3, 3, 3, 3, 3]             # clear even at q90 (mean + 1)


def replay_bins(state: str) -> list[dict]:
    if state not in ("overload", "quiet"):
        raise ValueError(f"state must be 'overload' or 'quiet', got {state!r}")
    means = _OVERLOAD if state == "overload" else _QUIET
    return [{"horizon_step": i, "predicted_mean": float(m), "predicted_q90": float(m + 1)} for i, m in enumerate(means)]


def bins_table_sql(schema: str, state: str) -> str:
    rows = ", ".join(f"({b['horizon_step']}, {b['predicted_mean']}, {b['predicted_q90']}, '{LABEL} {state}')" for b in replay_bins(state))
    # no column list: Databricks refuses a schema in CREATE OR REPLACE TABLE ... AS SELECT (found on the first run); the types come from the CASTs
    return (f"CREATE OR REPLACE TABLE {schema}.{BINS_TABLE} COMMENT 'M3 gate B {LABEL} data: not a forecast, not live' AS "
            f"SELECT CAST(horizon_step AS INT) AS horizon_step, CAST(predicted_mean AS DOUBLE) AS predicted_mean, "
            f"CAST(predicted_q90 AS DOUBLE) AS predicted_q90, label FROM VALUES {rows} AS t(horizon_step, predicted_mean, predicted_q90, label)")


def view_sql(schema: str) -> str:
    return (f"CREATE OR REPLACE VIEW {schema}.{VIEW} COMMENT 'M3 gate B {LABEL} view: always scored a minute ago' AS "
            f"SELECT current_timestamp() - INTERVAL {FRESH_MINUTES} MINUTE AS scored_at, 'KATL' AS apt_icao, "
            f"current_timestamp() + make_interval(0, 0, 0, 0, 0, 15 * horizon_step, 0) AS bin_start_ts, "
            f"horizon_step, predicted_mean, predicted_q90 FROM {schema}.{BINS_TABLE}")


def alert_query(schema: str) -> str:
    """The reviewed alert SQL (sql/m3/alert.sql) with exactly two substitutions: the test view for the real table, the replay AAR for `:aar`."""
    text = (Path(__file__).resolve().parents[2] / "sql" / "m3" / "alert.sql").read_text()
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--")).strip()
    inner = code.replace("skywatch.stream.demand_forecast", f"{schema}.{VIEW}").replace(":aar", str(REPLAY_AAR))
    if inner == code or f"{schema}.{VIEW}" not in inner or ":aar" in inner:
        raise RuntimeError("sql/m3/alert.sql no longer has the expected table name and :aar; review the Gate B substitution")
    return f"SELECT scored_at, run_age_min, bins_over, CASE WHEN warn THEN 1 ELSE 0 END AS warn_flag FROM (\n{inner}\n)"


def cleanup_sql(schema: str) -> list[str]:
    return [f"DROP VIEW IF EXISTS {schema}.{VIEW}", f"DROP TABLE IF EXISTS {schema}.{BINS_TABLE}"]


def expected_notifications(state: str, minutes: int) -> list[int]:
    """Minutes (from the first evaluation) at which an email is expected if `state` holds for `minutes` minutes, evaluated every EVAL_EVERY_MIN:
    the rule (`should_notify`): one when a warning starts, nothing while it stays on. A quiet state sends nothing."""
    replay_bins(state)
    out, prev = [], None
    for t in range(0, minutes + 1, EVAL_EVERY_MIN):
        cur = wr.WARN if state == "overload" else wr.OK
        if wr.should_notify(prev, cur):
            out.append(t)
        prev = cur
    return out


def alert_request(warehouse_id: str, email: str, query_text: str) -> dict:
    """The body for `databricks alerts-v2 create-alert --json`. The field names follow the Alerts v2 API as documented; unverified on this
    workspace until the first create call, which fails harmlessly if a name is wrong."""
    return {
        "display_name": DISPLAY_NAME,
        "query_text": query_text,
        "warehouse_id": warehouse_id,
        "custom_summary": f"{LABEL}: the forecast shows an overload in the next hour (test data, not live)",
        "evaluation": {
            "source": {"name": "warn_flag"},
            "comparison_operator": "GREATER_THAN",
            "threshold": {"value": {"double_value": 0}},
            "empty_result_state": "OK",   # the API refuses UNKNOWN here (first create call, 2026-12-31); an empty result means no warning
            "notification": {"notify_on_ok": False, "retrigger_seconds": RETRIGGER_SECONDS, "subscriptions": [{"user_email": email}]},
        },
        "schedule": {"quartz_cron_schedule": f"0 0/{EVAL_EVERY_MIN} * * * ?", "timezone_id": "UTC", "pause_status": "UNPAUSED"},
    }
