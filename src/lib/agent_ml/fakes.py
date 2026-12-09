"""Stand-ins for the offline harness (step 3): no Databricks, no compute, no model.

`FakeRunner` returns canned per-day gains; the verdict still comes from the real `rules.evaluate`
with the rule written in the spec, so the harness exercises the same decision code as a real run.
`ScriptedProposer` replays a fixed list of proposals (good ones and hostile ones)."""

from __future__ import annotations

import random
from dataclasses import dataclass

from ..experiments import rules
from ..experiments.spec import Experiment


def canned_gains(exp: Experiment, mean: float, sd: float = 0.02, seed: int = 0) -> dict[str, float]:
    rng = random.Random(seed)
    return {d: rng.gauss(mean, sd) for d in exp.days}


def verdict_line(exp: Experiment, gains: dict[str, float]) -> tuple[bool, str]:
    passed, text = rules.evaluate(exp.clauses, gains, exp.groups)
    return passed, f"{'CONFIRMED' if passed else 'NOT CONFIRMED'} | {text}"


@dataclass
class FakeRunner:
    effects: dict[frozenset, float]      # candidate columns -> mean gain the fake data will show
    sd: float = 0.02

    def run(self, exp: Experiment, columns: list[str]) -> dict[str, float]:
        return canned_gains(exp, self.effects.get(frozenset(columns), 0.0), self.sd, seed=len(columns))


@dataclass
class ScriptedProposer:
    proposals: list[dict]               # {"template", "spec", "reason", "explanation"}

    def __iter__(self):
        return iter(self.proposals)
