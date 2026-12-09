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
