# M1 uncertainty ranges — design and pass rule (written 2026-12-11, before any code or fit)

Status: **design for review.** Nothing is built or run. The numbers marked *decision* are choices, not
measurements; change them now, not after the first result.

## 1. Goal
Model 1 gives one number: minutes to touchdown. A controller needs a range ("12 to 19 min") that is right
about 80 % of the time. The range must be honest first (coverage) and narrow second (width).

## 2. Data and split (same days as the learning curve, so the results compare)
- Source `skywatch.stream`, the 38 usable days only (rule 3). The 6 thin days are in no set.
- **Test:** the same 8 held-out days as `experiments/m1_learning_curve.yml`.
- **Calibration:** 6 days from the 30-day pool, 1 or 2 per year, fixed seed 42 (*decision*).
- **Train:** the other 24 days. Every arm trains on these 24 days only, so arms differ in method, not data.
- Same 18 features and the champion params (`skywatch.ml.eta_touchdown@champion`), 3 seeds.

## 3. Arms (the methods)
| Arm | What it does |
|---|---|
| **N** (naive baseline) | Point model + one constant half-width: the 80th percentile of the absolute error on the calibration days |
| **C** (banded conformal) | Same point model; the half-width is the 80th percentile of the absolute error *inside each band of predicted minutes* (bands: <5, 5-10, 10-20, 20+ min; *decision*), from the calibration days |
| **Q** (quantile) | Two LightGBM models with `objective=quantile`, alpha 0.10 and 0.90, champion params otherwise; no calibration days used |

N is the floor: a range with a fixed width is always available, so a failed C or Q still ships N.

## 4. Metrics (per held-out day, mean over seeds)
- **coverage** = share of rows with truth inside [lo, hi]. Target 0.80.
- **width** = mean of (hi - lo) in minutes.

## 5. Pass rule (frozen before any fit)
A method (C or Q) is **calibrated** if both hold:
1. pooled coverage over the 8 test days is within 0.77 to 0.83, and
2. per-day coverage is within 0.70 to 0.90 on at least 6 of the 8 days.

A calibrated method **beats N** if its mean width is at least 10 % smaller than N's on at least 6 of the 8 days.

Outcome:
- C or Q is calibrated and beats N → ship the one with the smaller pooled width (if both, pick the narrower).
- Neither beats N, or neither is calibrated → ship N and record that the fancier methods did not help.
- N itself not calibrated (pooled coverage outside 0.77-0.83) → the *drift* finding: the error changes between
  periods, so a calibration made in the past is not safe in the future. That is a result, and it feeds the monitor.
The verdict is computed by code (a pure function with tests), not by me.

## 6. Known risks, named now
- **Drift.** The newest days (2026-10, 2026-11) had the worst MAE. Coverage on them may fall below 0.70.
  Expect to see it; do not tune the rule after seeing it.
- **Correlated rows.** Rows of one flight are not independent, so 25,000 rows per day is far fewer independent
  facts. Per-day coverage is noisy; this is why the rule uses 6 of 8 days and not only the pooled number.
- **Second look at the test days.** The 8 days were used for the learning curve. Three arms and one rule keep
  the number of choices small; the rule is written before the fit.

## 7. Build steps (no compute until step 3)
1. `src/lib/intervals.py`, pure Python/NumPy: `coverage`, `width`, `band_halfwidths`, `apply_bands`, the rule
   function `judge(...)`. Tests with boundary cases and three deliberate breakages, like `dq.py`.
2. The spec file and a small runner `src/run_intervals.py` (fits N/C/Q, writes `skywatch.ml.m1_intervals`).
   Offline test of the runner logic on synthetic data.
3. Commit the spec, then one serverless run (about 5 fits x 3 seeds, a few minutes), record the result here.
4. Only if a method ships: add `eta_lo` / `eta_hi` to `skywatch.stream.predictions` and show the range in the App
   and briefing. Add live coverage to the monitor. Both need a separate review.

## 8. Not in this plan
No change to the champion point model, no promotion (`promote_eta.py` and the gate stay as they are).
