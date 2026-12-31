"""Text checks for the arrivals-desk Genie files (sql/genie/). No Databricks calls.

Column names below were read from the workspace with DESCRIBE TABLE on 2026-12-23.
"""
import json
import re
from pathlib import Path

GENIE = Path(__file__).resolve().parent.parent / "sql" / "genie"

COLUMNS = {
    "skywatch.stream.predictions": {
        "scored_at", "model_version", "icao", "callsign", "ac_type", "apt_icao", "snapshot_ts",
        "dist_to_apt_nm", "predicted_eta_min", "predicted_touchdown_ts", "phase",
        "eta_lo_min", "eta_hi_min", "halfwidth_min"},
    "skywatch.stream.demand_forecast": {
        "scored_at", "model_version", "apt_icao", "bin_start_ts", "horizon_step", "arrivals_so_far",
        "predicted_q10", "predicted_q50", "predicted_q90", "predicted_mean"},
    "skywatch.stream.predictions_scored": {
        "scored_at", "model_version", "covered", "error_min", "halfwidth_min"},
    "skywatch.ml.eta_interval": {
        "model_version", "halfwidth_min", "target_coverage", "n_errors", "check_days",
        "check_coverage", "source", "created_at"},
}
ALLOWED_TABLES = set(COLUMNS)


def _blocks():
    return [b.strip() for b in (GENIE / "functions.sql").read_text().split("-- ;;") if b.strip()]


def _functions():
    return [b for b in _blocks() if "CREATE OR REPLACE FUNCTION" in b]


def _code(block):
    # drop SQL line comments and string literals (COMMENT text may mention words like "crew")
    block = re.sub(r"(?m)--.*$", "", block)
    return re.sub(r"'(?:[^']|'')*'", "''", block)


def test_expected_function_names():
    names = [re.search(r"FUNCTION (\S+?)\(", b).group(1) for b in _functions()]
    assert names == [f"skywatch.genie.{n}" for n in (
        "arrivals_in_next", "arrivals_count_next", "flight_eta", "capacity_risk",
        "capacity_risk_summary", "eta_range_info", "range_scorecard")]


def test_every_function_has_a_comment_and_returns_a_table():
    for b in _functions():
        assert re.search(r"\)\s*COMMENT '", b), b[:80]
        assert "RETURNS TABLE" in b


def test_parameters_have_comments():
    for b in _functions():
        head = b.split("RETURNS TABLE")[0]
        params = head.split("(", 1)[1].rsplit(")", 1)[0].strip()
        if params:
            assert " COMMENT '" in params, b[:80]


def test_reads_only_allowed_tables_and_never_writes():
    for b in _blocks():
        code = _code(b)
        assert not re.search(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|TRUNCATE)\b", code, re.I)
        for t in re.findall(r"\b(?:FROM|JOIN)\s+([\w.]+)", code, re.I):
            assert t in ALLOWED_TABLES, t


def test_columns_read_exist():
    # every column of an allowed table named in a function must be a real column
    for b in _functions():
        code = _code(b)
        tables = set(re.findall(r"\b(?:FROM|JOIN)\s+([\w.]+)", code, re.I))
        known = set().union(*(COLUMNS[t] for t in tables))
        every = set().union(*COLUMNS.values())
        for word in set(re.findall(r"\b[a-z_]+\b", code)):
            if word in every:
                assert word in known, (word, tables)


def test_latest_run_filter_in_run_based_functions():
    for b in _functions():
        if "range_scorecard" in b.split("(")[0] or "eta_range_info" in b.split("(")[0]:
            continue
        assert "max(scored_at)" in b, b[:80]


def test_no_crew_or_gate_numbers():
    for b in _functions():
        code = _code(b).lower()
        assert "crew" not in code and "gate" not in code
    for f in ("instructions.txt",):
        text = (GENIE / f).read_text().lower()
        assert "no gate data and no crew data" in text
        assert "never state how many crews" in text


def test_look_ahead_is_clamped():
    for name in ("arrivals_in_next", "arrivals_count_next"):
        b = next(x for x in _functions() if f".{name}(" in x)
        assert "least(greatest(minutes, 1), 180)" in b


def test_scorecard_floors():
    b = next(x for x in _functions() if ".range_scorecard(" in x)
    assert "count(*) < 200" in b          # insufficient_data below n = 200
    assert "count_if(covered) * 10 < count(*) * 7" in b   # integer compare for the 0.70 floor


def test_sample_questions_count():
    qs = [q for q in (GENIE / "sample_questions.txt").read_text().splitlines() if q.strip()]
    assert 8 <= len(qs) <= 12
    assert all(q.endswith("?") for q in qs)


def test_benchmarks_are_well_formed():
    data = json.loads((GENIE / "benchmarks.json").read_text())
    bms = data["benchmarks"]
    ids = [b["id"] for b in bms]
    assert len(ids) == len(set(ids))
    auto = [b for b in bms if b["kind"] == "auto"]
    manual = [b for b in bms if b["kind"] == "manual"]
    bar = data["pass_bar"]
    assert len(auto) == bar["auto_total"] and len(manual) == bar["manual_total"]
    assert 0 < bar["auto_min_passed"] <= bar["auto_total"]
    for b in auto:
        sql = b["reference_sql"]
        assert b["logic"] and b["question"]
        assert re.match(r"\s*SELECT\b", sql, re.I)
        for t in re.findall(r"\b(?:FROM|JOIN)\s+([\w.]+)", sql, re.I):
            assert t in ALLOWED_TABLES, t
    for b in manual:
        assert b["manual_pass"]


def test_crew_question_is_a_manual_benchmark():
    data = json.loads((GENIE / "benchmarks.json").read_text())
    assert any("crew" in b["question"].lower() and b["kind"] == "manual" for b in data["benchmarks"])
