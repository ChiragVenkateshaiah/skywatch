"""The M1 learning-curve spec: held-out days, nested arms, same year mix, reproducible."""
import importlib.util
import sys
from collections import Counter
from pathlib import Path

import yaml

from lib.experiments import spec as xspec

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "experiments" / "m1_learning_curve.yml"
_s = importlib.util.spec_from_file_location("mk", ROOT / "scripts" / "make_learning_curve_spec.py")
mk = importlib.util.module_from_spec(_s)
sys.modules["mk"] = mk
_s.loader.exec_module(mk)


def _days():
    raw = yaml.safe_load(SPEC.read_text())
    return sorted(str(d) for d in raw["folds"]["test"] + raw["folds"]["train"])


def test_spec_loads_and_judges_the_largest_arm_against_l20():
    e = xspec.load(SPEC)
    assert e.baseline == "L20" and e.rule_arm == "L30"
    assert len(e.folds) == 1 and len(e.folds[0]) == 8


def test_no_held_out_day_in_any_arm_and_arms_are_nested():
    e = xspec.load(SPEC)
    test = set(e.folds[0])
    a = {k: set(v) for k, v in e.arm_train_days.items()}
    assert all(not (v & test) for v in a.values())
    assert a["L10"] < a["L20"] < a["L30"]
    assert [len(a[k]) for k in ("L10", "L20", "L30")] == [10, 20, 30]


def test_held_out_has_two_days_per_year_and_arms_keep_the_year_mix():
    e = xspec.load(SPEC)
    assert Counter(d[:4] for d in e.folds[0]) == Counter({"2023": 2, "2024": 2, "2025": 2, "2026": 2})
    pool = Counter(d[:4] for d in e.arm_train_days["L30"])
    for k in ("L10", "L20"):
        mix = Counter(d[:4] for d in e.arm_train_days[k])
        for y, n in pool.items():  # within one day of the pool's share
            assert abs(mix[y] - n * int(k[1:]) / 30) <= 1.0


def test_regenerating_from_the_same_days_gives_the_same_file():
    assert mk.render(_days()) == SPEC.read_text()


def test_a_thin_day_is_never_used():
    thin = {"2025-09-01", "2025-11-01", "2026-01-01", "2026-03-01", "2026-05-01", "2026-06-01"}
    assert not (set(_days()) & thin)
