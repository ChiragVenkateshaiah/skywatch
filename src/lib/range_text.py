"""How a prediction range is written for people (docs/M1_RANGE_SHIP_PLAN.md step 4). Pure Python, no numpy,
so the App (app/lib is a copy of this file), the briefing and the tests all use the same rule.

Rounding is half-up (2.5 -> 3), not Python's round-half-even, so "2.5" and "3.5" never both become "2" and "4"
by accident. A range with a missing or non-finite end is not shown: the text is the plain ETA.
"""
from __future__ import annotations

import math

EN_DASH = "–"
# One fixed margin (today). Honest about the far end: on the v9 replay days this margin covered about 94 % of predictions under 5 minutes and about
# 63 to 69 % beyond 20 minutes (docs/ZERO_RUN_ANALYSES_2027-01.md), so the caption does not promise 8 in 10 for every aircraft.
CAPTION = ("Range = prediction ± a fixed margin set from the model's past errors. About 8 in 10 landings fall inside it overall "
           "(measured on days the model had not seen), but it holds less well for aircraft more than about 15 minutes out.")
_BANDED_SPREAD = 0.05     # widths differing by more than this many minutes are a margin per distance, not one fixed margin


def caption_for(half_widths) -> str | None:
    """The caption for the widths actually shown (one per row; missing, non-numeric, non-positive or infinite values are ignored).
    No usable width: None (no range is shown, so nothing to explain). One margin: CAPTION. Margins that differ: says the margin grows with
    distance and quotes the smallest and largest shown; it says the range AIMS at 8 in 10 at every distance, never that it is guaranteed.
    Pure Python (this file is shared with the App): any iterable of numbers works, a numpy array or a pandas Series included."""
    if half_widths is None:
        return None
    vals = [float(v) for v in half_widths if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0]
    if not vals:
        return None
    lo, hi = min(vals), max(vals)
    if hi - lo <= _BANDED_SPREAD:
        return CAPTION
    return (f"Range = prediction ± a margin that grows with how far out the aircraft is (about ±{half_up_1(lo)} min when it is a few minutes away, "
            f"up to ±{half_up_1(hi)} min further out). It aims at 8 in 10 landings inside it at every distance "
            "(checked on days the model had not seen).")


def half_up_1(x: float) -> str:
    """One decimal, half-up (2.95 -> 3.0), so the quoted margins never disagree with the whole-minute rounding rule."""
    return f"{math.floor(float(x) * 10 + 0.5) / 10:.1f}"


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
