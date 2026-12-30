"""How a prediction range is written for people (docs/M1_RANGE_SHIP_PLAN.md step 4). Pure Python, no numpy,
so the App (app/lib is a copy of this file), the briefing and the tests all use the same rule.

Rounding is half-up (2.5 -> 3), not Python's round-half-even, so "2.5" and "3.5" never both become "2" and "4"
by accident. A range with a missing or non-finite end is not shown: the text is the plain ETA.
"""
from __future__ import annotations

import math

EN_DASH = "–"
CAPTION = ("Range = prediction ± a margin set from the model's past errors. About 8 in 10 landings fall inside it "
           "(measured on days the model had not seen).")


def half_up(x: float) -> int:
    return int(math.floor(float(x) + 0.5))


def _ok(*vals) -> bool:
    return all(v is not None and isinstance(v, (int, float)) and math.isfinite(v) for v in vals)


def range_ints(lo, hi) -> tuple[int, int] | None:
    """(lo, hi) as whole minutes, or None when either end is missing, NaN or infinite, or hi < lo."""
    if not _ok(lo, hi) or hi < lo:
        return None
    return half_up(lo), half_up(hi)


def eta_text(eta, lo=None, hi=None) -> str:
    """'13 min (11–15)'; just '13 min' when there is no usable range. A missing ETA is an em dash."""
    if not _ok(eta):
        return "—"
    r = range_ints(lo, hi)
    return f"{half_up(eta)} min" if r is None else f"{half_up(eta)} min ({r[0]}{EN_DASH}{r[1]})"
