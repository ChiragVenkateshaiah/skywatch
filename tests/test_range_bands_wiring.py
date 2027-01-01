"""The notebooks cannot run here: pin what keeps the bands opt-in, approved before any write, and harmless when absent (docs/RANGE_BANDS_PLAN.md)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAL = (ROOT / "src" / "calibrate_crossfit.py").read_text()
SCORE = (ROOT / "src" / "score_eta.py").read_text()


def code(text):
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(("#", "# MAGIC")))


# ----------------------------------------------------------------------------------------------- calibrate_crossfit
def test_bands_are_off_by_default_so_the_frozen_constant_run_is_unchanged():
    assert 'dbutils.widgets.dropdown("bands", "false", ["false", "true"])' in CAL and 'BANDS = dbutils.widgets.get("bands") == "true"' in CAL
    assert "if BANDS:" in CAL
    # the original single-row write path is still there, untouched
    assert "if WRITE and ACCEPTED:" in CAL and "already has a row for v{VERSION}" in CAL and 'saveAsTable(TABLE)' in CAL


def test_writing_bands_needs_the_write_flag_an_accepted_check_the_approved_rule_and_no_existing_rows():
    assert 'dbutils.widgets.dropdown("bands_rule_approved", "false", ["false", "true"])' in CAL
    assert "if WRITE and BANDS_ACCEPTED:" in CAL
    block = CAL[CAL.index("if WRITE and BANDS_ACCEPTED:"):]
    assert block.index("RULE_APPROVED") < block.index("saveAsTable(BAND_TABLE)")                    # refused before any write
    assert "already has band rows for v{VERSION}" in block
    assert code(CAL).count("saveAsTable(BAND_TABLE)") == 1 and 'BAND_TABLE = f"{CATALOG}.ml.eta_interval_band"' in CAL


def test_bands_use_the_out_of_fold_values_and_check_the_registered_model_on_the_test_day_with_the_proposed_rule():
    assert 'rb.band_table(res["oof_pred"], res["oof_abs_err"])' in CAL
    assert "rb.band_coverage(" in CAL and "rb.accept_bands(" in CAL and "rb.SOURCE" in CAL
    assert "BANDS_ACCEPTED = verdict[\"accepted\"] and FROZEN" in CAL                              # an exploration (other fold count) is never written
    assert "PROPOSED" in CAL                                                                       # the notebook says the rule is not frozen


def test_the_bands_never_touch_the_constant_width_table_a_model_or_an_alias():
    c = code(CAL)
    assert c.count("saveAsTable(") == 2                                                            # the constant row and the band rows, nothing else
    assert "set_registered_model_alias" not in c and "transition" not in c


# ------------------------------------------------------------------------------------------------------ score_eta
def test_score_eta_uses_band_widths_only_when_a_complete_valid_set_exists_otherwise_the_constant_path_is_unchanged():
    assert 'BAND_TABLE = f"{CATALOG}.ml.eta_interval_band"' in SCORE and "rb.pick_band_widths(_bands, MODEL_VERSION)" in SCORE
    assert "spark.catalog.tableExists(BAND_TABLE)" in SCORE                                       # a missing table is the constant path
    assert "rb.range_for_bands(" in SCORE and "rs.range_for(score_pdf" in SCORE                    # both paths present
    assert re.search(r"if BAND_WIDTHS is not None:\n\s+_lo, _hi, _half = rb\.range_for_bands\(.*\)\nelse:\n\s+_lo, _hi, _half = rs\.range_for\(score_pdf", SCORE)
    assert "rs.pick_halfwidth(_widths, MODEL_VERSION)" in SCORE                                    # the constant width is still read


def test_score_eta_still_writes_the_same_range_columns_so_the_app_and_briefing_need_no_change():
    for col in ('score_pdf["eta_lo_min"]', 'score_pdf["eta_hi_min"]', 'score_pdf["halfwidth_min"]'):
        assert col in SCORE
    assert '"eta_lo_min", "eta_hi_min", "halfwidth_min", *ETA_FEATURES' in SCORE
    assert "rs.covered_sql(" in SCORE                                                              # coverage is computed from each row's own half-width
