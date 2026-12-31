"""The promotion-gate decision (docs/MLOPS_PLAN.md Track 4) — pure Python, no Spark/mlflow,
so it has a real pytest suite (tests/test_promotion.py) instead of only ever being exercised
by a live job run. `promote_eta.py` scores the challenger/champion (needs Spark + the loaded
models) and calls `evaluate_gate` with the resulting per-band MAE dicts.

`audit_row` (Track 8) builds the one-row record both `promote_eta.py` and `promote_demand.py`
append to `<catalog>.ml.promotion_audit` on every run — win or lose, applied or not. Kept here,
not inline in each notebook, so the two models can't drift into two different schemas.
"""

from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass, field
from typing import Any


@dataclass
class GateResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)


def evaluate_gate(
    challenger_bands: dict[str, float],
    champion_bands: dict[str, float] | None,
    min_improvement_pct: float,
    noise_band_pct: float,
    max_band_regression_min: float,
) -> GateResult:
    """`challenger_bands` / `champion_bands`: {band_label: MAE}, both must include "ALL".
    `champion_bands=None` means no `@champion` exists yet — bootstrap promotion, auto-pass.

    Passes if the overall MAE improves by at least `min_improvement_pct`, OR is within
    `noise_band_pct` of the champion (not meaningfully worse) — AND no individual band's MAE
    is worse than the champion's by more than `max_band_regression_min` minutes. A band
    improving is never a problem; only regression beyond the tolerance blocks promotion.
    """
    if champion_bands is None:
        return GateResult(True, ["no @champion exists yet — bootstrap promotion"])

    champ_all, chal_all = champion_bands["ALL"], challenger_bands["ALL"]
    improvement_pct = 100 * (champ_all - chal_all) / champ_all
    overall_ok = improvement_pct >= min_improvement_pct or improvement_pct >= -noise_band_pct

    band_regressions = {
        band: chal_mae - champion_bands[band]
        for band, chal_mae in challenger_bands.items()
        if band != "ALL"
        and band in champion_bands
        and chal_mae - champion_bands[band] > max_band_regression_min
    }

    passed = overall_ok and not band_regressions
    reasons = [f"overall MAE {chal_all:.3f} vs champion {champ_all:.3f} ({improvement_pct:+.1f}%)"]
    if not overall_ok:
        reasons.append(
            f"FAILS: worse than champion by more than the {noise_band_pct}% noise band "
            f"and short of the {min_improvement_pct}% improvement bar"
        )
    if band_regressions:
        reasons.append(
            f"FAILS: band regression > {max_band_regression_min} min in "
            f"{ {k: round(v, 3) for k, v in band_regressions.items()} }"
        )
    return GateResult(passed, reasons)


def audit_row(
    model_name: str,
    challenger_version: int,
    champion_version_before: int | None,
    gate: GateResult,
    applied: bool,
) -> dict[str, Any]:
    """One row for `<catalog>.ml.promotion_audit` — an append-only record of every promote job
    run, whether it passed, and whether it was actually applied. `champion_version_before` is
    `None` on a bootstrap promotion (no `@champion` existed yet).
    """
    return {
        "audited_at": _dt.datetime.now(_dt.timezone.utc),
        "model_name": model_name,
        "challenger_version": int(challenger_version),
        "champion_version_before": None if champion_version_before is None else int(champion_version_before),
        "gate_verdict": "PASS" if gate.passed else "HOLD",
        "applied": bool(applied),
        "reasons": " | ".join(gate.reasons),
    }


class NoRangeError(RuntimeError):
    """Promotion refused: the challenger's version has no stored range width (docs/RANGE_WIDTH_PLAN.md section 4)."""


def require_range_for_apply(interval_rows: list[dict], challenger_version, apply: bool, allow_no_range: bool) -> str:
    """The promotion guard. With `apply` false nothing is checked. With `apply` true the challenger's exact version
    must have a row with a positive finite half-width in `eta_interval`, or `allow_no_range` must be set on purpose
    (then the range disappears until a width exists). Raises NoRangeError; otherwise returns a line to print."""
    if not apply:
        return "dry run: range guard not applied"
    v = int(challenger_version)
    ok = any(int(r["model_version"]) == v and r.get("halfwidth_min") is not None
             and math.isfinite(float(r["halfwidth_min"])) and float(r["halfwidth_min"]) > 0 for r in interval_rows)
    if ok:
        return f"range guard: eta_interval has a row for version {v}"
    if allow_no_range:
        return (f"range guard OVERRIDDEN (allow_no_range=true): version {v} has no width, so there will be no range "
                "in the App or the briefing until one is written")
    raise NoRangeError(f"refusing to promote: eta_interval has no usable row for version {v}. Run calibrate_crossfit "
                       "(or calibrate_interval) first, or set allow_no_range=true to promote without a range")
