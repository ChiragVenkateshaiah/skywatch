"""The window notebook and its two jobs cannot run here: pin what makes them safe (docs/COLLECTION_WINDOW_PLAN.md). Written alongside the build."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NB = (ROOT / "src" / "window_asof.py").read_text()
COLLECT = (ROOT / "resources" / "skywatch.collectwindow.job.yml").read_text()
PROCESS = (ROOT / "resources" / "skywatch.windowprocess.job.yml").read_text()


def code(text):
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(("#", "# MAGIC")))


def test_the_notebook_prints_only_unless_write_is_true_and_the_exit_comes_before_every_write():
    assert 'dbutils.widgets.dropdown("write", "false", ["false", "true"])' in NB and 'WRITE = dbutils.widgets.get("write") == "true"' in NB
    assert NB.index("if not WRITE:") < NB.index("def put(") < NB.index("n1, n2, n3 = put(")
    assert code(NB).count("saveAsTable(") == 1 and code(NB).count("DELETE FROM") == 1


def test_it_writes_only_the_three_window_tables_never_the_tables_the_app_reads():
    c = code(NB)
    for table in (r"\bpredictions\b", r"\bdemand_forecast\b(?!`)", r"predictions_scored", r"irregularity_flags", r"ops_briefings", r"model_health", r"eta_interval\b.*saveAsTable"):
        assert not re.search(r"saveAsTable\([^)]*" + table, c), table
    assert "n1, n2, n3 = put(wa.PREDICTIONS_TABLE, preds), put(wa.FORECAST_TABLE, fc), put(wa.SCORED_TABLE, scored)" in c
    assert not re.search(r"\bput\(\s*[\"']", c)                                  # a table name is never written as a literal
    assert 'f"{ML}.{table}"' in c                                           # the ml schema, with a table name that comes from the three constants only
    assert "set_registered_model_alias" not in c and "transition" not in c      # no alias is touched


def test_a_rerun_replaces_only_this_windows_rows_and_every_row_is_labelled():
    assert "DELETE FROM {full} WHERE window_start = timestamp(" in NB
    assert 'out["run_kind"], out["window_start"], out["window_end"]' in NB and "wa.RUN_KIND" in NB
    assert "[{wa.RUN_KIND}]" in NB                                           # every printed result line says what it is


def test_it_uses_the_tested_helpers_for_the_logic_and_the_production_freshness_window():
    for call in ("wa.asof_times(", "wa.demand_valid_times(", "wa.inbound_sql(STREAM, FRESH, MAX_DIST, asof_ts=T)", "wa.match_touchdowns(", "wa.pick_one_per_landing(",
                 "wa.coverage_summary(", "wa.forecast_vs_actual(", "wa.demand_asof(", "wa.demand_context(", "wc.poll_health(", "wc.cadence_report(", "wc.expected_polls("):
        assert call in NB, call
    assert 'dbutils.widgets.text("freshness_min", "1")' in NB


def test_it_refuses_missing_times_naive_zones_and_a_window_that_crosses_midnight():
    assert "window_start and window_end are required" in NB
    assert NB.count(".astimezone(dt.timezone.utc)") == 2 and "W0.date() != W1.date()" in NB          # both the start and the end are normalised to UTC
    assert "no inbound aircraft at any as-of time" in NB and "no data in the window" in NB


def test_it_reconstructs_with_the_champions_and_checks_the_feature_signature_like_score_eta():
    assert "if sig_cols != ETA_FEATURES:" in NB and 'M1_ALIAS = f"{ML}.eta_touchdown", "champion"' in NB
    assert "rs.pick_halfwidth(_w, M1_VERSION)" in NB and "rs.range_for(" in NB          # a version without a stored width gets NO range, never an invented one


# -------------------------------------------------------------------------------------------------------------------- the jobs
def test_neither_job_has_a_schedule_so_nothing_starts_by_itself():
    for name, text in (("collect", COLLECT), ("process", PROCESS)):
        assert not re.search(r"^\s*schedule:", text, re.M) and "quartz_cron" not in text, name


def test_the_collection_job_is_one_run_with_a_timeout_and_the_duration_as_a_run_parameter():
    assert "notebook_path: ../src/poller.py" in COLLECT and 'poll_seconds: "{{job.parameters.poll_seconds}}"' in COLLECT
    assert re.search(r'name: poll_seconds\s+default: "14400"', COLLECT)
    timeout = int(re.search(r"timeout_seconds:\s*(\d+)", COLLECT).group(1))
    assert 14400 < timeout <= 14400 + 3600                                     # room over the default window, but a stuck run cannot run for a day
    assert "max_concurrent_runs: 1" in COLLECT and len(re.findall(r"^\s*- task_key:", COLLECT, re.M)) == 1


def test_the_processing_job_runs_pipeline_then_gold_then_asof_and_never_resets_the_live_tables():
    order = [PROCESS.index(f"- task_key: {k}") for k in ("medallion", "gold", "asof")]
    assert order == sorted(order) and len(re.findall(r"^\s*- task_key:", PROCESS, re.M)) == 3
    assert "depends_on: [{task_key: medallion}]" in PROCESS and "depends_on: [{task_key: gold}]" in PROCESS
    assert "mode: serving" in PROCESS and "reset" not in code(PROCESS)         # the demo refresh resets (and clears) the live tables; this must not
    assert "demo_refresh_prepare" not in PROCESS
    assert re.search(r'name: write\s+default: "false"', PROCESS) and 'write: "{{job.parameters.write}}"' in PROCESS    # print-only unless asked
    assert 'serving_hours: "{{job.parameters.gold_hours}}"' in PROCESS and re.search(r'name: gold_hours\s+default: "24"', PROCESS)
    assert "max_concurrent_runs: 1" in PROCESS and re.search(r"timeout_seconds:\s*\d+", PROCESS)
