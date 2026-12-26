"""src/lib/experiments: spec, folds, rules, checkpoint, calendar features, and the Arc 1 spec files."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lib.experiments import checkpoint, features, folds, rules, spec  # noqa: E402

SPECS = ROOT / "experiments"


def test_day_folds_and_pair_folds_hold_every_day_once():
    days = [f"2025-01-{i:02d}" for i in range(1, 28)]
    f = folds.day_folds(days, 5)
    assert len(f) == 5 and sorted(d for x in f for d in x) == days
    pairs = {f"2025-02-{i:02d}": f"2024-02-{i:02d}" for i in range(1, 21)}
    pf = folds.pair_folds(pairs, 5)
    flat = [d for x in pf for d in x]
    assert len(flat) == len(set(flat)) == 40 and all(pairs[k] in x for x in pf for k in x if k in pairs)


def test_rule_clauses_all_must_hold():
    groups = {"fog": [f"f{i}" for i in range(20)], "clear": [f"c{i}" for i in range(20)]}
    clauses = [rules.Clause("fog", min_wins=15, min_mean_gain=0.02), rules.Clause("clear", min_mean_gain=-0.01)]
    good = {**{f"f{i}": 0.05 for i in range(20)}, **{f"c{i}": 0.0 for i in range(20)}}
    assert rules.evaluate(clauses, good, groups)[0]
    bad = {**good, **{f"f{i}": -0.01 for i in range(6)}, **{f"f{i}": 0.01 for i in range(6, 20)}}
    assert not rules.evaluate(clauses, bad, groups)[0]            # too few wins


def test_the_two_arc1_rules_as_clauses():
    groups = {"fog": [f"f{i}" for i in range(20)], "clear": [f"c{i}" for i in range(20)]}
    fog_c = [rules.Clause("fog", min_wins=15, min_mean_gain=0.02), rules.Clause("clear", min_mean_gain=-0.01)]
    for fog_g, clear_g, expect in [([0.05] * 15 + [-0.01] * 5, [0.0] * 20, True),
                                   ([0.05] * 14 + [-0.01] * 6, [0.0] * 20, False),     # too few wins
                                   ([0.01] * 20, [0.0] * 20, False),                    # gain too small
                                   ([0.05] * 20, [-0.02] * 20, False)]:                 # clear days worse
        gains = {**{f"f{i}": g for i, g in enumerate(fog_g)}, **{f"c{i}": g for i, g in enumerate(clear_g)}}
        assert rules.evaluate(fog_c, gains, groups)[0] is expect
    prod_c = [rules.Clause("all", min_wins=19, min_mean_gain=0.02, worst_floor=-0.10)]
    for g, expect in [([0.04] * 19 + [-0.01] * 8, True), ([0.04] * 18 + [-0.01] * 9, False),
                      ([0.015] * 27, False), ([0.05] * 26 + [-0.12], False)]:
        assert rules.evaluate(prod_c, {f"d{i}": x for i, x in enumerate(g)}, {})[0] is expect


def test_checkpoint_pending_and_the_data_guard():
    fits = checkpoint.all_fits(2, ["B", "S"], [1, 2])
    assert len(fits) == 8
    assert checkpoint.pending(fits, {(0, "B", 1), (0, "B", 2)}) == fits[2:]
    checkpoint.check_data({100}, 100)
    checkpoint.check_data(set(), 100)
    with pytest.raises(ValueError):
        checkpoint.check_data({100}, 101)


def test_calendar_features():
    out = features.add_calendar_features(pd.DataFrame({"obs_date": ["2024-01-01", "2024-07-01"]}))
    assert out["era_day"].tolist() == [0.0, 182.0]
    assert out["doy_sin"].between(-1, 1).all() and out["doy_cos"].between(-1, 1).all()


def test_the_arc1_specs_load_and_match_what_was_written_in_the_plan():
    e2 = spec.load(SPECS / "weather_exp2_fog.yml")
    assert len(e2.days) == 40 and len(e2.groups["fog"]) == 20 and len(e2.folds) == 5
    assert len(e2.fits()) == 30 and e2.needs_weather() and not e2.needs_calendar()
    assert e2.clauses == [rules.Clause("fog", min_wins=15, min_mean_gain=0.02), rules.Clause("clear", min_mean_gain=-0.01)]
    e3 = spec.load(SPECS / "weather_exp3_ablation.yml")
    assert set(e3.arms) == {"B", "C", "W", "S", "F", "E", "Q"} and e3.report_only and e3.needs_calendar()
    e4 = spec.load(SPECS / "weather_exp4_prod_sky.yml")
    assert len(e4.days) == 27 and e4.source == "adsbx" and len(e4.fits()) == 30
    assert e4.clauses == [rules.Clause("all", min_wins=19, min_mean_gain=0.02, worst_floor=-0.10)]
    assert len({e2.spec_hash, e3.spec_hash, e4.spec_hash}) == 3


def test_days_are_text_not_yaml_dates():
    for name in ("weather_exp2_fog", "weather_exp4_prod_sky"):
        e = spec.load(SPECS / f"{name}.yml")
        assert all(isinstance(d, str) and len(d) == 10 for d in e.days)
        assert all(isinstance(d, str) for f in e.folds for d in f)
        assert all(isinstance(d, str) for g in e.groups.values() for d in g)


def test_a_bad_spec_is_refused(tmp_path):
    p = tmp_path / "bad.yml"
    p.write_text((SPECS / "weather_exp4_prod_sky.yml").read_text().replace("wx_vis_sm", "wx_nonsense"))
    with pytest.raises(ValueError):
        spec.load(p)
    p.write_text((SPECS / "weather_exp4_prod_sky.yml").read_text().replace("arm: S\n", "arm: Z\n"))
    with pytest.raises(ValueError):
        spec.load(p)


# ---- learning-curve experiments: a fixed test set and a smaller training pool per arm
def _holdout_spec(tmp_path, arm_a_days, test=("2025-01-01", "2025-02-01")):
    import yaml
    doc = {"name": "lc", "data": {"schema": "skywatch.stream", "source": "adsbx"},
           "folds": {"kind": "holdout", "test": list(test),
                     "train": ["2024-06-01", "2024-07-01", "2024-08-01", "2024-09-01"]},
           "arms": {"A": {"train_days": arm_a_days}, "D": {}}, "seeds": [1], "baseline": "A",
           "params_from": "skywatch.ml.eta_touchdown@champion", "results_table": "skywatch.ml.lc",
           "rule": {"arm": "D", "clauses": [{"group": "all", "min_wins": 2, "min_mean_gain": 0.02}]}}
    p = tmp_path / "lc.yml"
    p.write_text(yaml.safe_dump(doc))
    return spec.load(p)


def test_holdout_folds_one_fold_with_the_test_days_and_an_arm_pool(tmp_path):
    e = _holdout_spec(tmp_path, ["2024-06-01", "2024-07-01"])
    assert e.folds == [["2025-01-01", "2025-02-01"]] and len(e.days) == 6
    assert e.arm_train_days == {"A": ["2024-06-01", "2024-07-01"]} and e.fits() == [(0, "A", 1), (0, "D", 1)]


def test_an_arm_pool_that_contains_a_test_day_is_refused(tmp_path):
    with pytest.raises(ValueError, match="held-out"):
        _holdout_spec(tmp_path, ["2024-06-01", "2025-01-01"])


def test_an_arm_pool_with_a_day_outside_the_experiment_is_refused(tmp_path):
    with pytest.raises(ValueError, match="not in the experiment"):
        _holdout_spec(tmp_path, ["2019-01-01"])


def test_a_day_in_both_test_and_train_lists_is_refused(tmp_path):
    import yaml
    p = tmp_path / "x.yml"
    p.write_text(yaml.safe_dump({"name": "x", "data": {"schema": "s.t", "source": "a"},
                                 "folds": {"kind": "holdout", "test": ["2025-01-01"], "train": ["2025-01-01"]},
                                 "arms": {"B": {}}, "seeds": [1], "params_from": "m@c", "results_table": "a.b.c",
                                 "rule": {"report_only": True}}))
    with pytest.raises(ValueError, match="both"):
        spec.load(p)


def test_existing_specs_load_with_no_arm_pools():
    # Specs that declare no per-arm train_days load with empty pools. Two files in experiments/ are not
    # plain arm specs: m1_learning_curve.yml declares train_days on purpose (next test), and
    # m1_intervals.yml is read by src/lib/intervals.py, has no "arms" and is not loaded by spec.load.
    for f in SPECS.glob("*.yml"):
        if f.name in ("m1_learning_curve.yml", "m1_intervals.yml"):
            continue
        assert spec.load(f).arm_train_days == {}, f.name


def test_learning_curve_spec_loads_with_its_declared_arm_pools():
    e = spec.load(SPECS / "m1_learning_curve.yml")
    assert {arm: len(days) for arm, days in e.arm_train_days.items()} == {"L10": 10, "L20": 20, "L30": 30}
