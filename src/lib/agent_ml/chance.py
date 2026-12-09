"""Step 3b of docs/AGENT_ML_PLAN.md: how often does a template's frozen rule pass *by chance*?

The test is a sign-flip permutation on the finished Arc 1 results. For each held-out day we know the
paired gain of an arm over the baseline. If the arm had no real effect, the sign of each day's gain
would be a coin flip. So: keep each day's gain size, flip its sign at random, ask the rule whether it
passes, repeat many times. The pass share is the chance-pass rate p for that rule.

For the n-th proposal the bar is the corrected one (policy.adjusted_rule); the chance of at least one
false pass within a budget of N proposals is `1 - prod(1 - p_n)` (proposals treated as independent:
an assumption, stated in the report).

Limits: it assumes the days are independent and that the gain sizes are typical for a null arm. Real
null arms may have smaller gains (then p is over-stated) or share a day-level drift (then it is
under-stated). It tells the size of the problem; it does not prove a budget safe."""

from __future__ import annotations

import random
from dataclasses import dataclass, replace

from ..experiments.rules import Clause, evaluate
from .policy import Template, adjusted_rule


@dataclass
class ChanceRow:
    n: int                 # the n-th proposal on the template
    bar: float | None      # its corrected mean-gain bar (first positive bar), for the table
    p: float               # chance of a pass under the sign-flip null


def clauses_for(template: Template, n: int) -> list[Clause]:
    return [Clause(**c) for c in adjusted_rule(template, n)["clauses"]]


def chance_pass_rate(gains: dict[str, float], clauses: list[Clause], groups: dict[str, list[str]],
                     sims: int = 2000, seed: int = 0) -> float:
    rng, passes = random.Random(seed), 0
    mags = {d: abs(g) for d, g in gains.items()}
    for _ in range(sims):
        flipped = {d: m if rng.random() < 0.5 else -m for d, m in mags.items()}
        ok, _ = evaluate(clauses, flipped, groups)
        passes += ok
    return passes / sims


def chance_table(template: Template, gains: dict[str, float], max_n: int = 8, sims: int = 2000,
                 seed: int = 0) -> list[ChanceRow]:
    rows = []
    for n in range(1, max_n + 1):
        cl = clauses_for(template, n)
        bar = next((c.min_mean_gain for c in cl if c.min_mean_gain and c.min_mean_gain > 0), None)
        rows.append(ChanceRow(n, bar, chance_pass_rate(gains, cl, template.exp.groups, sims, seed + n)))
    return rows


def cumulative(rows: list[ChanceRow]) -> list[float]:
    """P(at least one false pass among the first n proposals)."""
    out, none = [], 1.0
    for r in rows:
        none *= 1 - r.p
        out.append(1 - none)
    return out


def largest_budget(rows: list[ChanceRow], limit: float = 0.10) -> int:
    """The most proposals whose cumulative false-pass chance stays at or under `limit` (0 if even the first exceeds it)."""
    return sum(1 for c in cumulative(rows) if c <= limit)


def with_step(template: Template, step: float) -> Template:
    return replace(template, step=step)
