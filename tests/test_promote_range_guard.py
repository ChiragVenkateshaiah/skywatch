"""Promotion guard (docs/RANGE_WIDTH_PLAN.md section 4): apply=true refuses without a width for the challenger's version."""
from pathlib import Path

import pytest

from lib import promotion as pm

ROOT = Path(__file__).resolve().parents[1]
NB = (ROOT / "src" / "promote_eta.py").read_text()
JOB = (ROOT / "resources" / "skywatch.promote.job.yml").read_text()
ROWS = [{"model_version": 9, "halfwidth_min": 2.2765}]


def test_apply_with_a_row_for_the_challenger_version_is_allowed():
    assert "row" in pm.require_range_for_apply(ROWS, 9, apply=True, allow_no_range=False)


def test_apply_without_any_row_refuses_with_a_named_error():
    with pytest.raises(pm.NoRangeError, match="version 14"):
        pm.require_range_for_apply([], 14, apply=True, allow_no_range=False)


def test_apply_with_only_another_versions_row_refuses():
    with pytest.raises(pm.NoRangeError):
        pm.require_range_for_apply(ROWS, 14, apply=True, allow_no_range=False)         # v9's width is not v14's
    with pytest.raises(pm.NoRangeError):
        pm.require_range_for_apply([{"model_version": 13, "halfwidth_min": 2.0}], 14, apply=True, allow_no_range=False)


def test_a_row_without_a_usable_width_does_not_count():
    for bad in (0, -1.0, float("nan"), float("inf"), None):
        with pytest.raises(pm.NoRangeError):
            pm.require_range_for_apply([{"model_version": 14, "halfwidth_min": bad}], 14, apply=True, allow_no_range=False)


def test_the_override_allows_a_promotion_without_a_range_and_says_so():
    msg = pm.require_range_for_apply([], 14, apply=True, allow_no_range=True)
    assert "no range" in msg.lower()


def test_dry_run_is_unaffected_whatever_the_table_holds():
    for rows in ([], ROWS):
        for allow in (False, True):
            pm.require_range_for_apply(rows, 14, apply=False, allow_no_range=allow)   # never raises


def test_version_compared_as_integers():
    pm.require_range_for_apply([{"model_version": "9", "halfwidth_min": 2.0}], 9, apply=True, allow_no_range=False)


# ---- wiring ------------------------------------------------------------------------------------

def test_notebook_runs_the_guard_before_anything_changes():
    assert 'dbutils.widgets.text("allow_no_range", "false")' in NB
    assert 'ALLOW_NO_RANGE = dbutils.widgets.get("allow_no_range").lower() == "true"' in NB
    i = NB.index("require_range_for_apply(")
    for later in ("set_model_version_tag(", "set_registered_model_alias(", "saveAsTable("):
        assert i < NB.index(later)
    assert "challenger_mv.version, APPLY, ALLOW_NO_RANGE" in NB
    assert "if APPLY:" in NB.split("# MAGIC %md ### 1b", 1)[1].split("# MAGIC %md ## 2.", 1)[0]      # a dry run never reads the table
    assert NB.count("set_registered_model_alias(") == 1


def test_job_has_the_widget_default_false():
    assert "allow_no_range: ${var.eta_allow_no_range}" in JOB
    dbx = (ROOT / "databricks.yml").read_text()
    assert 'eta_allow_no_range:' in dbx
    block = dbx.split("eta_allow_no_range:", 1)[1].split("\n\n", 1)[0]
    assert 'default: "false"' in block
    assert 'apply: "false"' in (ROOT / "resources" / "skywatch.retrain.job.yml").read_text()   # retrain stays a dry run
