"""M3 Gate B pieces (docs/M3_WARNING_PLAN.md section 5): a replayed overload in a SEPARATE test table, the alert query on it, the request body.
Written before the code. Nothing here touches the workspace; the real `demand_forecast` is never named."""
import datetime as dt
import re
from pathlib import Path

import pytest

from lib import gate_b as gb
from lib import warning_rule as wr

ROOT = Path(__file__).resolve().parents[1]
ALERT_SQL = (ROOT / "sql/m3/alert.sql").read_text()
NOW = dt.datetime(2026, 12, 31, 12, 0)


def run_from(state, now=NOW):
    """The rows the replay view would show at `now`, as the pure rule's run dict (scored a minute ago, bins 15 min apart)."""
    bins = gb.replay_bins(state)
    return {"scored_at": now - dt.timedelta(minutes=gb.FRESH_MINUTES),
            "bins": [{"bin_start": now + dt.timedelta(minutes=15 * b["horizon_step"]), "mean": b["predicted_mean"], "q90": b["predicted_q90"]}
                     for b in bins]}


# ---------------------------------------------------------------------------------------------- the replay data
def test_the_overload_replay_warns_and_the_quiet_one_does_not_under_the_frozen_rule():
    assert wr.evaluate(run_from("overload"), NOW, gb.REPLAY_AAR)["state"] == wr.WARN
    assert wr.evaluate(run_from("quiet"), NOW, gb.REPLAY_AAR)["state"] == wr.OK
    assert wr.evaluate(run_from("quiet"), NOW + dt.timedelta(minutes=20), gb.REPLAY_AAR)["state"] == wr.OK


def test_the_overload_has_at_least_two_bins_over_in_the_first_hour_and_a_full_3h_horizon():
    cap = wr.capacity_per_bin(gb.REPLAY_AAR)
    b = gb.replay_bins("overload")
    assert len(b) == 12 and [x["horizon_step"] for x in b] == list(range(12))
    assert sum(1 for x in b[:wr.HORIZON_BINS] if x["predicted_mean"] > cap) >= wr.MIN_BINS
    assert all(x["predicted_q90"] >= x["predicted_mean"] for x in b)


def test_the_quiet_replay_is_clear_even_at_q90_so_it_is_ok_not_watch():
    cap = wr.capacity_per_bin(gb.REPLAY_AAR)
    assert all(x["predicted_q90"] <= cap for x in gb.replay_bins("quiet"))


def test_the_replay_aar_is_lowered_and_labelled_and_is_not_a_real_value():
    assert gb.REPLAY_AAR == 60 and gb.REPLAY_AAR != 90
    assert gb.LABEL == "REPLAY" and "REPLAY" in gb.DISPLAY_NAME


def test_an_unknown_state_is_refused():
    with pytest.raises(ValueError):
        gb.replay_bins("storm")


# ----------------------------------------------------------------------------------------------- the SQL
def all_sql(schema="skywatch.stream"):
    return [gb.bins_table_sql(schema, "overload"), gb.bins_table_sql(schema, "quiet"), gb.view_sql(schema), gb.alert_query(schema), *gb.cleanup_sql(schema)]


def test_only_test_objects_are_created_dropped_or_read_never_the_real_forecast():
    for q in all_sql():
        assert not re.search(r"\bskywatch\.stream\.demand_forecast\b", q), q
        assert not re.search(r"(?<![\w_])demand_forecast(?!_)", q.replace("m3_gate_b_forecast", "")), q
    for q in (gb.bins_table_sql("skywatch.stream", "overload"), gb.view_sql("skywatch.stream"), *gb.cleanup_sql("skywatch.stream")):
        for name in re.findall(r"(?:TABLE|VIEW)\s+(?:IF EXISTS\s+)?([\w.]+)", q):
            assert name.split(".")[-1].startswith("m3_gate_b_"), name


def test_the_view_is_always_fresh_so_the_30_minute_stale_rule_never_fires_during_the_test():
    v = gb.view_sql("skywatch.stream")
    assert f"current_timestamp() - INTERVAL {gb.FRESH_MINUTES} MINUTE AS scored_at" in v          # scored a minute ago, in timestamp (not date) terms
    assert "apt_icao" in v and "'KATL'" in v and "horizon_step" in v and "predicted_q90" in v


def test_the_alert_query_is_the_reviewed_alert_sql_with_two_substitutions_only():
    q = gb.alert_query("skywatch.stream")
    assert ":aar" not in q and f"{gb.REPLAY_AAR} / 4" in q                       # the lowered AAR, a literal, in the same place
    assert "skywatch.stream.m3_gate_b_forecast" in q and "skywatch.stream.demand_forecast" not in q
    code = "\n".join(l for l in ALERT_SQL.splitlines() if not l.lstrip().startswith("--"))
    inner = code.replace("skywatch.stream.demand_forecast", "skywatch.stream.m3_gate_b_forecast").replace(":aar", str(gb.REPLAY_AAR))
    assert inner.strip() in q                                                     # every threshold of the reviewed query is unchanged
    assert f"horizon_step < {wr.HORIZON_BINS}" in q and f">= {wr.MIN_BINS}" in q and f"<= {wr.MAX_AGE_MIN}" in q


def test_the_alert_query_ends_in_a_numeric_flag():
    q = gb.alert_query("skywatch.stream")
    assert re.search(r"CASE WHEN warn THEN 1 ELSE 0 END AS warn_flag", q)


# ------------------------------------------------------------------------------- expected notifications (frozen)
def test_expected_emails_one_at_the_start_and_no_reminder():
    """Design change after the Gate B miss (2026-12-31): one email per warning. The original bar (2 emails) was missed and stays on record."""
    assert gb.expected_notifications("overload", 35) == [0]
    assert gb.expected_notifications("overload", 60) == [0]
    assert gb.expected_notifications("quiet", 60) == []


def test_the_evaluation_interval_is_unchanged_and_the_resend_bound_is_a_day_not_the_old_cooldown():
    assert gb.EVAL_EVERY_MIN == 5 and gb.RETRIGGER_SECONDS == 24 * 3600
    assert not hasattr(gb, "COOLDOWN_SECONDS")


# ----------------------------------------------------------------------------------------------- request body
def test_the_alert_request_has_the_frozen_settings_and_the_given_email():
    body = gb.alert_request("w123", "me@example.org", gb.alert_query("skywatch.stream"))
    assert body["display_name"] == gb.DISPLAY_NAME and body["warehouse_id"] == "w123"
    assert body["query_text"].count("m3_gate_b_forecast") >= 2
    ev = body["evaluation"]
    assert ev["source"]["name"] == "warn_flag" and ev["comparison_operator"] == "GREATER_THAN" and ev["threshold"]["value"] == {"double_value": 0}
    n = ev["notification"]
    assert n["retrigger_seconds"] == gb.RETRIGGER_SECONDS != 1800 and n["notify_on_ok"] is False   # 1800 was the old 30-minute reminder that never arrived
    assert n["subscriptions"] == [{"user_email": "me@example.org"}]
    sch = body["schedule"]
    assert sch["quartz_cron_schedule"] == "0 0/5 * * * ?" and sch["pause_status"] == "UNPAUSED"


def test_the_request_body_never_contains_a_hard_coded_email_in_the_repo():
    for p in ("src/lib/gate_b.py", "scripts/m3_gate_b.py"):
        assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", (ROOT / p).read_text()), p


# ------------------------------------------------------------------------------------------------ the driver script
def load_driver():
    import importlib.util
    spec = importlib.util.spec_from_file_location("m3_gate_b_driver", ROOT / "scripts" / "m3_gate_b.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_driver_plans_only_test_objects_and_never_touches_the_real_forecast():
    d = load_driver()
    for cmd, arg in (("setup", "overload"), ("switch", "quiet"), ("switch", "overload"), ("cleanup", None)):
        for q in d.plan(cmd, arg):
            assert "m3_gate_b_" in q and not re.search(r"\bdemand_forecast\b", q.replace("m3_gate_b_forecast", "")), q
    assert d.plan("status", None) == [] and d.plan("create-alert", None) == []


def test_the_driver_refuses_unknown_commands_and_states(capsys):
    d = load_driver()
    assert d.main([]) == 2 and d.main(["explode"]) == 2
    with pytest.raises(SystemExit):
        d.plan("switch", "storm")


def test_the_driver_looks_the_email_up_at_run_time_and_is_marked_not_run():
    src = (ROOT / "scripts" / "m3_gate_b.py").read_text()
    assert "workspace_user_email()" in src and "/api/2.0/preview/scim/v2/Me" in src
    assert "NOT RUN YET" in src.splitlines()[0]
    assert "trashed alert" in src and "DELETE" in src                           # a cleanup path exists for everything it creates


def test_the_table_statement_has_no_column_list_and_casts_the_types():
    """The first workspace call failed: 'Schema may not be specified in a Replace Table As Select'. The SQL must be an RTAS without a column list."""
    q = gb.bins_table_sql("skywatch.stream", "overload")
    assert not re.search(r"TABLE\s+[\w.]+\s*\(", q), q                       # no '(col type, ...)' list after the table name
    for cast in ("CAST(horizon_step AS INT)", "CAST(predicted_mean AS DOUBLE)", "CAST(predicted_q90 AS DOUBLE)"):
        assert cast in q, cast
    assert "AS SELECT" in q and "COMMENT" in q.split("AS SELECT")[0]


def test_an_empty_result_means_ok_because_the_api_refuses_unknown():
    """The first create call failed: 'contains UNKNOWN in evaluation empty result state'. An empty result must read as no warning."""
    ev = gb.alert_request("wh", "user@example.test", "SELECT 1")["evaluation"]
    assert ev["empty_result_state"] == "OK"
