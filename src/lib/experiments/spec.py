"""Load and validate an experiment spec (`experiments/*.yml`); hash its bytes.

The hash is stored with every result row, so "the rule was written first" can be checked: the spec
file is committed before the run and the rows carry its hash."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from lib.smoothing import SMOOTH_COLUMNS, windows_needed

from .checkpoint import all_fits
from .features import CALENDAR_COLUMNS
from .folds import day_folds, pair_folds
from .rules import Clause

WEATHER_COLUMNS = {"wx_wind_kt", "wx_gust_kt", "wx_headwind_kt", "wx_crosswind_kt", "wx_vis_sm",
                   "wx_ceiling_ft", "wx_ifr", "wx_age_min", "wx_flow_kt"}


@dataclass(frozen=True)
class Experiment:
    name: str
    description: str
    schema: str                                  # where gold_arrival_tracks / gold_touchdowns live
    source: str                                  # data source tag: never mix sources inside one experiment
    weather_table: str | None
    days: list[str]
    groups: dict[str, list[str]]
    folds: list[list[str]]
    arms: dict[str, list[str]]                   # arm -> columns added to the base features
    baseline: str
    seeds: list[int]
    params_from: str                             # the model whose hyper-parameters every arm uses
    results_table: str
    min_rows_per_day: int = 3000                 # a listed day with fewer training rows stops the run
    arm_train_days: dict[str, list[str]] = field(default_factory=dict)   # arm -> its training pool (default: every non-held-out day)
    clauses: list[Clause] = field(default_factory=list)
    rule_arm: str | None = None
    report_only: bool = False
    spec_hash: str = ""

    def fits(self) -> list[tuple[int, str, int]]:
        return all_fits(len(self.folds), self.arms, self.seeds)

    def needs_weather(self) -> bool:
        return any(c in WEATHER_COLUMNS for cols in self.arms.values() for c in cols)

    def needs_calendar(self) -> bool:
        return any(c in CALENDAR_COLUMNS for cols in self.arms.values() for c in cols)

    def smoothing_windows(self) -> set[int]:
        """The trailing windows (seconds) some arm asks for; empty for every spec that adds no smoothed column."""
        return windows_needed(c for cols in self.arms.values() for c in cols)

    def needs_smoothing(self) -> bool:
        return bool(self.smoothing_windows())


def _day(x) -> str:
    """YAML turns an unquoted 2024-06-01 into a date object; days are always ISO text here."""
    return x.isoformat() if hasattr(x, "isoformat") else str(x)


def spec_hash(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def load(path: str | Path) -> Experiment:
    path = Path(path)
    raw = yaml.safe_load(path.read_text())
    arms = {name: list(a.get("add") or []) for name, a in raw["arms"].items()}
    baseline = raw.get("baseline", "B")
    if baseline not in arms:
        raise ValueError(f"baseline arm {baseline!r} is not defined")
    known = WEATHER_COLUMNS | set(CALENDAR_COLUMNS) | SMOOTH_COLUMNS
    for name, cols in arms.items():
        bad = [c for c in cols if c not in known]
        if bad:
            raise ValueError(f"arm {name}: unknown columns {bad}")
    arm_train_days = {name: sorted(_day(d) for d in a["train_days"]) for name, a in raw["arms"].items()
                      if a.get("train_days")}
    f = raw["folds"]
    if f["kind"] == "holdout":
        test, train = sorted(_day(d) for d in f["test"]), sorted(_day(d) for d in f["train"])
        if set(test) & set(train):
            raise ValueError(f"days in both the test and the train list: {sorted(set(test) & set(train))}")
        days, folds, groups = sorted(test + train), [test], {}
    elif f["kind"] == "pairs":
        pairs = {_day(k): _day(v) for k, v in f["pairs"].items()}
        days, folds = sorted([*pairs, *pairs.values()]), pair_folds(pairs, f["k"])
        groups = {"fog": sorted(pairs), "clear": sorted(pairs.values())} if f.get("names") is None else {
            f["names"][0]: sorted(pairs), f["names"][1]: sorted(pairs.values())}
    elif f["kind"] == "days":
        days = sorted(_day(d) for d in f["days"])
        folds, groups = day_folds(days, f["k"]), {}
    else:
        raise ValueError(f"unknown folds kind {f['kind']!r}")
    for name, pool in arm_train_days.items():
        leaked = sorted(set(pool) & {d for fold in folds for d in fold})
        if leaked:
            raise ValueError(f"arm {name}: train_days contain held-out days {leaked}")
        unknown_days = sorted(set(pool) - set(days))
        if unknown_days:
            raise ValueError(f"arm {name}: train_days not in the experiment's days {unknown_days}")
    rule = raw.get("rule") or {}
    clauses = [Clause(**c) for c in rule.get("clauses", [])]
    rule_arm = rule.get("arm")
    if clauses and rule_arm not in arms:
        raise ValueError("a rule needs `arm:` naming the arm it judges")
    if not clauses and not rule.get("report_only"):
        raise ValueError("a spec needs a rule (clauses) or `report_only: true`")
    for c in clauses:
        if c.group != "all" and c.group not in groups:
            raise ValueError(f"rule clause names unknown group {c.group!r}")
    return Experiment(
        name=raw["name"], description=raw.get("description", "").strip(), schema=raw["data"]["schema"],
        source=raw["data"]["source"], weather_table=raw["data"].get("weather_table"),
        days=days, groups=groups, folds=folds, arms=arms, baseline=baseline, seeds=list(raw["seeds"]),
        min_rows_per_day=int(raw["data"].get("min_rows_per_day", 3000)), params_from=raw["params_from"], results_table=raw["results_table"], clauses=clauses,
        rule_arm=rule_arm, report_only=bool(rule.get("report_only")), arm_train_days=arm_train_days,
        spec_hash=spec_hash(path))
