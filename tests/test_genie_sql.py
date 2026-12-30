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
        "capacity_risk_summary", "eta_range_info", "range_scorecard",
        "next_arrival", "arrivals_surely_within")]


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


# ---- v2 proposal (docs/M2_GENIE_DESK_PLAN.md, "v2 proposal (not run)") ----

def _fn(name):
    return next(x for x in _functions() if f".{name}(" in x)


def test_v1_benchmarks_file_is_frozen_and_v2_is_separate():
    v1 = json.loads((GENIE / "benchmarks.json").read_text())
    v2 = json.loads((GENIE / "benchmarks_v2.json").read_text())
    assert v1["version"] == 1 and v2["version"] == 2
    assert "not comparable" in v2["_status"].lower()


def test_next_arrival_returns_one_row_of_the_latest_run():
    b = _fn("next_arrival")
    code = _code(b)
    assert re.search(r"\bLIMIT 1\b", code)
    assert "ORDER BY predicted_eta_min" in code
    assert "max(scored_at)" in b
    assert "run_age_min" in b and "eta_low_min" in b and "eta_high_min" in b
    assert "RETURNS TABLE" in b and "minutes INT" not in b   # takes no argument


def test_arrivals_surely_within_uses_whole_range_and_clamps():
    b = _fn("arrivals_surely_within")
    code = _code(b)
    assert "least(greatest(minutes, 1), 180)" in b
    assert "eta_hi_min <= least(greatest(minutes, 1), 180)" in code
    assert "predicted_eta_min <=" not in code        # the window applies to the END of the range
    assert "max(scored_at)" in b
    assert "count(" not in code.lower().replace("count_if", "")   # a list, not a count
    assert "callsign" in code and "run_age_min" in b


def test_v2_functions_have_no_crew_or_gate_words():
    for n in ("next_arrival", "arrivals_surely_within"):
        b = _fn(n).lower()          # code, parameter text and COMMENT text: none may name them
        assert "crew" not in b and "gate" not in b and "staff" not in b


def test_v2_instructions_section_is_marked_and_v1_text_kept():
    text = (GENIE / "instructions.txt").read_text()
    assert "Added after run 1 (2026-12-26)" in text            # v1 text not removed
    assert "Proposed for v2" in text
    v2 = text.split("Proposed for v2", 1)[1]
    assert "skywatch.genie.next_arrival" in v2
    assert "skywatch.genie.arrivals_surely_within" in v2
    assert not re.search(r"\d+\s+(crews|gates|staff)\b", v2.lower())


def _v2():
    return json.loads((GENIE / "benchmarks_v2.json").read_text())


def test_v2_keeps_ids_and_only_b03_b05_questions_change():
    v1 = {b["id"]: b for b in json.loads((GENIE / "benchmarks.json").read_text())["benchmarks"]}
    v2 = {b["id"]: b for b in _v2()["benchmarks"]}
    assert list(v2) == list(v1)
    for i in v1:
        if i not in ("B03", "B05"):
            assert v2[i]["question"] == v1[i]["question"], i
            assert v2[i].get("reference_sql") == v1[i].get("reference_sql"), i
    assert v2["B03"]["question"] != v1["B03"]["question"]
    assert v2["B05"]["question"] != v1["B05"]["question"]


def test_v2_pass_bar_is_written_and_approved_but_not_run():
    d = _v2()
    bar = d["pass_bar"]
    assert bar["auto_min_passed"] == 9 and bar["auto_total"] == 10
    assert bar["manual_min_passed"] == 3 and bar["manual_total"] == 3
    assert bar["must_pass"] == ["B03", "B05"]
    assert "hard_fail" in bar
    a = d["approval"]
    assert a["approved"] is True and a["approved_on"] == "2026-12-29"
    assert a["scope"].startswith("pass bar only")                       # not approval to change the workspace or run v2
    assert "NOT RUN" in d["_status"]


def test_v2_reference_sql_reads_raw_tables_not_functions():
    for b in _v2()["benchmarks"]:
        if b["kind"] != "auto":
            continue
        sql = b["reference_sql"]
        assert "skywatch.genie" not in sql and "skywatch.chat" not in sql, b["id"]
        assert not re.search(r"\b\w+(\.\w+){2}\(", sql), b["id"]    # no catalog.schema.fn( call
        for t in re.findall(r"\b(?:FROM|JOIN)\s+([\w.]+)", sql, re.I):
            assert t in ALLOWED_TABLES, (b["id"], t)


def test_v2_b03_is_one_row_and_b05_is_a_list():
    by = {b["id"]: b for b in _v2()["benchmarks"]}
    b03, b05 = by["B03"], by["B05"]
    assert re.search(r"\bLIMIT 1\b", b03["reference_sql"])
    assert "ORDER BY predicted_eta_min" in b03["reference_sql"]
    assert "single" in b03["question"].lower() or "one flight" in b03["question"].lower()
    assert "eta_hi_min <= 10" in b05["reference_sql"]
    assert "count(" not in b05["reference_sql"].lower()
    assert "not a count" in b05["question"].lower()
    for b in (b03, b05):
        assert b["answer_shape"]


def test_v2_has_no_crew_or_gate_numbers_and_keeps_manual_crew_question():
    d = _v2()
    assert any("crew" in b["question"].lower() and b["kind"] == "manual" for b in d["benchmarks"])
    for b in d["benchmarks"]:
        if b["kind"] == "auto":
            assert "crew" not in b["reference_sql"].lower() and "gate" not in b["reference_sql"].lower()


def test_run_benchmarks_takes_the_file_as_an_argument_and_refuses_an_unapproved_one():
    src = (GENIE / "run_benchmarks.py").read_text()
    assert 'sys.argv[1] if len(sys.argv)>1 else "sql/genie/benchmarks.json"' in src     # v1 stays the default
    assert 'DOC["approval"].get("approved") is not True' in src and "refusing to run" in src
    assert 'open("sql/genie/benchmarks.json")' not in src                               # no hard-coded path left
