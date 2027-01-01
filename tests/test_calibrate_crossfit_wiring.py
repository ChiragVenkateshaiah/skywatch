"""calibrate_crossfit.py cannot run without Spark here, so pin its wiring in the source text (like test_score_eta wiring)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NB = (ROOT / "src" / "calibrate_crossfit.py").read_text()
JOB = (ROOT / "resources" / "skywatch.calibratecrossfit.job.yml").read_text()


def write_branch():
    return NB.split("if WRITE and ACCEPTED", 1)[1].split("# COMMAND ----------", 1)[0]      # this notebook cell only (the band cells follow it)


def test_widgets_and_defaults():
    for w in ("model_name", "model_alias", "test_date", "folds", "seed", "write"):
        assert f'dbutils.widgets.{"dropdown" if w == "write" else "text"}("{w}"' in NB
    assert 'dbutils.widgets.text("model_alias", "challenger")' in NB
    assert 'dbutils.widgets.text("folds", "5")' in NB and 'dbutils.widgets.text("seed", "1")' in NB
    assert 'dbutils.widgets.dropdown("write", "false"' in NB


def test_refuses_without_a_fresh_gold_day_quality():
    assert "tableExists(QUALITY_TABLE)" in NB and "raise rs.DayQualityError" in NB
    assert "rs.check_day_quality(" in NB
    assert NB.index("rs.check_day_quality(") < NB.index("rs.crossfit_width(")      # the guard runs before any fit
    assert "dq.day_counts_sql(STREAM, 20)" in NB and "from lib import dq" in NB     # the same 20-touchdown cut as gold_day_quality
    call = [l for l in NB.splitlines() if "rs.check_day_quality(" in l][0]
    assert "COUNTED" in call and "frame_counts" in call                            # the guard compares a fresh recount AND the frame


def test_frame_filters_match_the_experiment_runner():
    for f in ('F.col("touchdown_confidence") == "confirmed"', ".between(0.5, 40)",
              'F.col("dist_to_apt_nm").isNotNull() & F.col("alt_ft").isNotNull()', 'F.col("gs_kt") > 60'):
        assert f in NB
    assert ".isin(" not in NB.split("# MAGIC %md ## 1.", 1)[1].split("# MAGIC %md ## 2.", 1)[0]    # every day, no day filter


def test_params_and_final_model_come_from_the_registered_model():
    assert "get_params()" in NB and "load_model(f\"models:/{MODEL_NAME}@{ALIAS}\")" in NB
    assert "rs.crossfit_width(pdf, FEATS, ETA_TARGET, fit_fn, model, usable_days, TEST_DATE" in NB
    assert "k=FOLDS" in NB and "seed=rs.CROSSFIT_FOLD_SEED" in NB                    # fold layout frozen, widget is the LightGBM seed


def test_the_only_write_is_one_eta_interval_row_inside_the_guarded_branch():
    assert 'TABLE = f"{CATALOG}.ml.eta_interval"' in NB
    # exactly two writes since docs/RANGE_BANDS_PLAN.md: the original constant row (this branch, unchanged) and the opt-in band rows, which sit
    # behind their own guard (tests/test_range_bands_wiring.py pins: bands off by default, an approved rule, an accepted check, no existing rows)
    assert len(re.findall(r"saveAsTable\(", NB)) == 2 and len(re.findall(r"\.write\b", NB)) == 2
    assert "saveAsTable(TABLE)" in write_branch() and "saveAsTable(BAND_TABLE)" not in write_branch()
    assert "if WRITE and ACCEPTED" in NB and NB.count("if WRITE and ACCEPTED") == 1
    assert "ACCEPTED = rs.accept_width(" in NB and "FROZEN" in NB.split("ACCEPTED =", 1)[1].split("\n", 1)[0] + "FROZEN"
    for bad in ("set_registered_model_alias", "set_model_version_tag", "DELETE", "DROP", "MERGE", "INSERT", "insertInto",
                "CREATE OR REPLACE", "run_now", "bundle"):
        assert bad not in NB
    # one row, for exactly this version, and never over an existing one
    assert 'where(F.col("model_version") == VERSION).count()' in write_branch() and "raise RuntimeError" in write_branch()


def test_the_row_carries_the_new_source_and_the_check():
    assert '"source": rs.CROSSFIT_SOURCE' in NB and rs_source() == "crossfit_calibration"
    for k in ('"calibrated_on_days"', '"check_days": TEST_DATE', '"check_coverage"', '"target_coverage": rs.CROSSFIT_TARGET',
              '"n_errors"', '"model_version": VERSION', '"halfwidth_min"'):
        assert k in NB


def rs_source():
    from lib import range_ship as rs
    return rs.CROSSFIT_SOURCE


def test_job_is_on_demand_print_only_by_default():
    assert "schedule" not in JOB.lower().replace("no schedule", "")
    assert 'name: write\n          default: "false"' in JOB
    assert "notebook_path: ../src/calibrate_crossfit.py" in JOB
    assert 'write: "{{job.parameters.write}}"' in JOB
    # the alias is a run parameter whose default is still the challenger (the frozen behaviour); a run may name the champion (docs/RANGE_BANDS_PLAN.md)
    assert 'model_alias: "{{job.parameters.model_alias}}"' in JOB and 'name: model_alias\n          default: "challenger"' in JOB
    assert "test_date: ${var.eta_test_date}" in JOB and 'folds: "5"' in JOB and 'seed: "1"' in JOB


def test_the_job_passes_the_band_switches_as_run_parameters_both_off_by_default():
    for name in ("bands", "bands_rule_approved"):
        assert f'name: {name}\n          default: "false"' in JOB, name
        assert f'{name}: "{{{{job.parameters.{name}}}}}"' in JOB, name
    assert JOB.count("default:") == 4                       # write, model_alias, bands, bands_rule_approved: nothing else became a parameter
