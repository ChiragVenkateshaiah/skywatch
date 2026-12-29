import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NB = (ROOT / "src/m3_replay_report.py").read_text()
JOB = (ROOT / "resources/skywatch.m3replayreport.job.yml").read_text()


def test_notebook_compiles_and_is_print_only():
    compile(NB, "m3_replay_report.py", "exec")
    assert not re.search(r"saveAsTable|\.write\b|INSERT|CREATE|DELETE|MERGE|dbutils\.jobs|requests\.", NB, re.I)
    assert 'dbutils.widgets.dropdown("write", "false"' in NB and "print-only" in NB


def test_notebook_has_no_aar_default_and_uses_the_pure_modules():
    assert 'dbutils.widgets.text("aar", "")' in NB
    assert "wi.build_runs" in NB and "wi.build_actual_by_bin" in NB and "wr.replay" in NB
    assert "touchdown_confidence = 'confirmed'" in NB


def test_job_is_on_demand_and_never_writes():
    assert "schedule" not in JOB.replace("no schedule", "")
    assert 'write: "false"' in JOB and "src/m3_replay_report.py" in JOB
    assert re.search(r'name: aar\n\s+default: ""', JOB)
