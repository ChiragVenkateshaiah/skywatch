"""The pass rule as data. A rule is a list of clauses; the experiment passes only if all hold.

Each clause looks at one group of held-out days (`all`, or a named group such as `fog`) and
checks any of: `min_wins` (days with gain > 0), `min_mean_gain`, `worst_floor` (the worst day).
Gains are fractions, (baseline MAE - arm MAE) / baseline MAE."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Clause:
    group: str = "all"
    min_wins: int | None = None
    min_mean_gain: float | None = None
    worst_floor: float | None = None


def evaluate(clauses: list[Clause], gains: dict[str, float], groups: dict[str, list[str]]) -> tuple[bool, str]:
    """(passed, one-line text). `gains` maps day -> gain; `groups` maps a group name to its days."""
    parts, passed = [], True
    for c in clauses:
        days = list(gains) if c.group == "all" else [d for d in groups[c.group] if d in gains]
        if not days:
            return False, f"{c.group}: no days with a result"
        g = [gains[d] for d in days]
        wins, mean, worst = sum(x > 0 for x in g), sum(g) / len(g), min(g)
        ok = ((c.min_wins is None or wins >= c.min_wins)
              and (c.min_mean_gain is None or mean >= c.min_mean_gain)
              and (c.worst_floor is None or worst >= c.worst_floor))
        passed = passed and ok
        bits = [f"{c.group}: won {wins}/{len(g)}" + (f" (need {c.min_wins})" if c.min_wins is not None else ""),
                f"mean {mean:+.1%}" + (f" (need {c.min_mean_gain:+.1%})" if c.min_mean_gain is not None else "")]
        if c.worst_floor is not None:
            bits.append(f"worst {worst:+.1%} (floor {c.worst_floor:+.0%})")
        parts.append(" ".join(bits) + (" ✓" if ok else " ✗"))
    return passed, " | ".join(parts)
