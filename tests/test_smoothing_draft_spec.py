"""Pins the draft smoothing spec (docs/SMOOTHING_PLAN.md) before any code or run exists."""
from pathlib import Path

import pytest
import yaml

from lib.experiments import spec

ROOT = Path(__file__).resolve().parents[1]
DRAFT = ROOT / "experiments" / "m1_smoothing.yml"
LC = ROOT / "experiments" / "m1_learning_curve.yml"
NEW = {f"{a}_sm{w}_{b}" for w in (180, 300) for a, b in (("gs", "kt"), ("vrate", "fpm"), ("closure", "kt"), ("turn_rate", "dps"))}


@pytest.fixture
def known():
    """Kept for the other tests' signatures: the columns are registered in lib/smoothing now, no patch is needed."""
    from lib.smoothing import SMOOTH_COLUMNS
    assert SMOOTH_COLUMNS == NEW


def iso(d):
    return d.isoformat() if hasattr(d, "isoformat") else str(d)


def test_the_spec_moved_to_the_runner_folder_and_loads_but_has_not_been_run():
    """2026-12-30: the user chose 'move the spec, list the fits, no compute'. It now sits where the runner reads it. It has no results
    table yet (nothing ran); the result is written into docs/SMOOTHING_PLAN.md only after a run."""
    assert DRAFT.parent.name == "experiments" and not (ROOT / "experiments" / "_drafts" / "m1_smoothing.yml").exists()
    e = spec.load(DRAFT)
    assert e.name == "m1_smoothing" and len(e.fits()) == 9


def test_it_loads_once_the_columns_are_known(known):
    e = spec.load(DRAFT)
    assert set(e.arms) == {"B", "S180", "S300"} and e.baseline == "B" and e.rule_arm == "S180"
    assert len(e.fits()) == 9 and e.seeds == [1, 2, 3]
    assert e.params_from == "skywatch.ml.eta_touchdown@champion" and e.results_table == "skywatch.ml.m1_smoothing"


def test_same_days_and_pool_as_the_learning_curve(known):
    lc = yaml.safe_load(LC.read_text())
    e = spec.load(DRAFT)
    assert e.folds[0] == sorted(iso(d) for d in lc["folds"]["test"]) and len(e.folds[0]) == 8
    pool = sorted(iso(d) for d in lc["arms"]["L30"]["train_days"])
    raw = yaml.safe_load(DRAFT.read_text())
    assert sorted(iso(d) for d in raw["folds"]["train"]) == pool and len(pool) == 30
    assert not set(pool) & set(e.folds[0])
    assert e.source == yaml.safe_load(LC.read_text())["data"]["source"]


def test_each_arm_adds_only_its_own_windows_columns(known):
    e = spec.load(DRAFT)
    assert e.arms["B"] == []
    assert set(e.arms["S180"]) == {c for c in NEW if "_sm180_" in c} and len(e.arms["S180"]) == 4
    assert set(e.arms["S300"]) == {c for c in NEW if "_sm300_" in c} and len(e.arms["S300"]) == 4
    assert not set(e.arms["S180"]) & set(e.arms["S300"])


def test_the_frozen_rule_matches_the_plan_and_the_learning_curve(known):
    e = spec.load(DRAFT)
    assert len(e.clauses) == 1 and e.clauses[0].group == "all"
    assert (e.clauses[0].min_wins, e.clauses[0].min_mean_gain) == (6, 0.02)
    lc = spec.load(LC)
    assert (lc.clauses[0].min_wins, lc.clauses[0].min_mean_gain) == (6, 0.02)       # same bar, so results compare
    assert not e.report_only
    plan = (ROOT / "docs" / "SMOOTHING_PLAN.md").read_text()
    for needle in ("2 %", "6 of the 8", "report only", "S180", "trailing", "180 s", "300 s"):
        assert needle in plan, needle


def test_the_plan_names_every_new_column():
    plan = (ROOT / "docs" / "SMOOTHING_PLAN.md").read_text()
    for c in NEW:
        assert f"`{c}`" in plan, c
