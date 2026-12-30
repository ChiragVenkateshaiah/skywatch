"""The one-off that creates skywatch.stream.gold_day_quality without rebuilding any other gold table (docs/DATA_SCALEUP_PLAN.md, B6)."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
NB = (ROOT / "src" / "gold_day_quality_once.py").read_text()
CODE = "\n".join(l for l in NB.splitlines() if not l.lstrip().startswith("#"))      # the markdown comments are not code
JOB = yaml.safe_load((ROOT / "resources" / "skywatch.golddayquality.job.yml").read_text())["resources"]["jobs"]["skywatch_gold_day_quality"]


def test_it_uses_the_tested_helper_and_not_a_copy_of_the_rule():
    assert "dq.day_quality_dataframe(spark, S, MIN_TD)" in CODE and "from lib import dq" in CODE
    assert "16500" not in CODE.replace(",", "") and "0.95" not in CODE            # thresholds live in lib/dq.py only


def test_it_writes_only_gold_day_quality_and_only_when_asked():
    creates = re.findall(r"CREATE OR REPLACE TABLE ([^\s]+)", CODE)
    assert creates == ["{S}.gold_day_quality"]
    assert "saveAsTable" not in CODE and "DELETE" not in CODE.upper() and "DROP " not in CODE.upper()
    assert 'dbutils.widgets.dropdown("write", "false"' in CODE
    i_write, i_create = CODE.index("if WRITE:"), CODE.index("CREATE OR REPLACE TABLE")
    assert i_write < i_create                                                    # the CREATE sits inside the write branch


def test_it_matches_the_table_properties_of_the_gold_build():
    build = (ROOT / "src" / "build_gold.py").read_text()
    props = re.search(r'TBLPROPS = "([^"]+)"', build).group(1)
    assert props in CODE


def test_the_job_is_on_demand_and_print_only_by_default():
    assert "schedule" not in JOB and JOB["max_concurrent_runs"] == 1
    assert {p["name"]: p["default"] for p in JOB["parameters"]} == {"write": "false"}
    task = JOB["tasks"][0]["notebook_task"]
    assert task["notebook_path"] == "../src/gold_day_quality_once.py"
    assert task["base_parameters"]["write"] == "{{job.parameters.write}}"
