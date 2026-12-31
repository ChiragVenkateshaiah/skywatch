import re
from pathlib import Path

from lib import warning_rule as wr

ROOT = Path(__file__).resolve().parents[1]
SQL = (ROOT / "sql/m3/alert.sql").read_text()
CODE = "\n".join(line for line in SQL.splitlines() if not line.lstrip().startswith("--"))


def test_draft_is_marked_not_deployed():
    assert "NOT DEPLOYED" in SQL.splitlines()[1]


def test_thresholds_match_the_rule_constants():
    assert f"horizon_step < {wr.HORIZON_BINS}" in CODE
    assert f":aar / {60 // wr.BIN_MIN}" in CODE and wr.BIN_MIN == 15
    assert f">= {wr.MIN_BINS}" in CODE
    assert f"<= {wr.MAX_AGE_MIN}" in CODE
    assert re.search(r"predicted_mean\s*>\s*:aar", CODE) and "predicted_mean >=" not in CODE   # strictly greater
    assert CODE.count("timestampdiff(MINUTE,") == 2 and not re.search(r"\b(HOUR|SECOND|DAY)\b", CODE)


def test_no_other_numeric_threshold_sneaks_in():
    nums = {int(n) for n in re.findall(r"(?<![\w.])\d+(?![\w.])", CODE)}
    assert nums == {wr.HORIZON_BINS, wr.MIN_BINS, wr.MAX_AGE_MIN}, nums


def test_reads_only_and_has_no_aar_default():
    assert not re.search(r"\b(insert|update|delete|merge|drop|create|alter)\b", CODE, re.I)
    assert re.search(r"/ 4\b", CODE) and ":aar" in CODE and "DEFAULT" not in CODE.upper()
