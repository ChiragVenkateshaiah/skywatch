# M1 uncertainty ranges — design and pass rule (written 2026-12-11, before any code or fit)

Status: **design accepted by the user on 2026-12-11** (80 % coverage, cross-fitting, 4 bands, thresholds as
written, fallback N, same 8 test days). Nothing is built or run yet. The numbers marked *decision* are choices,
not measurements; they are frozen now.

## 1. Goal
Model 1 gives one number: minutes to touchdown. A controller needs a range ("12 to 19 min") that is right
about 80 % of the time. The range must be honest first (coverage) and narrow second (width).

## 2. Data and split (same days as the learning curve, so the results compare)
- Source `skywatch.stream`, the 38 usable days only (rule 3). The 6 thin days are in no set.
- **Test:** the same 8 held-out days as `experiments/m1_learning_curve.yml`.
- **Train and calibrate by cross-fitting (user decision):** the 30 pool days are split into 5 day-folds of 6 days,
  year-stratified, seed 42. For each fold, a point model trains on the other 24 days and its absolute errors on the
  6 left-out days are kept. Together this gives out-of-sample errors for all 30 days. The **final point model trains
  on all 30 days.** The widths of N and C come from those 30 days of out-of-sample errors. The final model is a little
  better than the 24-day models that made the errors, so ranges come out slightly wide: the safe direction.
- Same 18 features and the champion params (`skywatch.ml.eta_touchdown@champion`), 3 seeds.

## 3. Arms (the methods)
| Arm | What it does |
|---|---|
| **N** (naive baseline) | Point model (30 days) + one constant half-width: the 80th percentile of the out-of-sample absolute error |
| **C** (banded conformal) | Same point model; the half-width is the 80th percentile of the absolute error *inside each band of predicted minutes* (bands: <5, 5-10, 10-20, 20+ min; *decision*), from the out-of-sample errors |
| **Q** (quantile) | Two LightGBM models with `objective=quantile`, alpha 0.10 and 0.90, champion params otherwise, trained on the 30 days; no calibration needed |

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
1. ✅ (2026-12-11, 12 tests, 5 mutations caught) `src/lib/intervals.py`, pure Python/NumPy: `coverage`, `width`, `band_halfwidths`, `apply_bands`, the rule
   function `judge(...)`. Tests with boundary cases and three deliberate breakages, like `dq.py`.
2. The spec file and a small runner `src/run_intervals.py` (cross-fits, then fits N/C/Q, writes `skywatch.ml.m1_intervals`).
   Offline test of the runner logic on synthetic data.
3. Commit the spec, then one serverless run (per seed: 5 cross-fit fits + the final point model + 2 quantile models; 3 seeds; a few minutes), record the result here.
4. Only if a method ships: add `eta_lo` / `eta_hi` to `skywatch.stream.predictions` and show the range in the App
   and briefing. Add live coverage to the monitor. Both need a separate review.

## 8. Not in this plan
No change to the champion point model, no promotion (`promote_eta.py` and the gate stay as they are).

### Step 2 status (2026-12-11)
✅ Spec `experiments/m1_intervals.yml` (test and pool copied from the learning curve; a test checks they match).
✅ `src/lib/intervals_fit.py` (cross-fit and N/C/Q for one seed, models injected) with 6 offline tests and 4 deliberate
breakages caught: the fold's own days leaking into its model, the test days leaking into the final model, a wrong
half-width, a wrong quantile. ✅ Notebook `src/run_intervals.py` and job `resources/skywatch.intervals.job.yml`
(`bundle validate` OK). Not run on Databricks yet. A seed is saved as soon as it ends (a quota stop loses one seed).
Known limit: a banded range has equal coverage in each band, which does not guarantee a smaller *mean* width than
one constant range. C beating N by 10 % is a real question, not a given.

### Step 3 result (2026-12-11): the frozen rule says **ship N** (a constant-width range)
Run `m1_intervals` (spec hash in `skywatch.ml.experiment_runs`), 3 seeds, about 4 min, 72 rows in `skywatch.ml.m1_intervals`.
Pooled over the 8 test days: **N** coverage 0.814, width 4.04 min; **C** coverage 0.809, width 3.90 (3.5 % narrower);
**Q** coverage 0.780, width 4.43 (10 % wider). All three are calibrated by the pooled and per-day rule
(N 8 of 8 days in 0.70-0.90, C 7 of 8, Q 8 of 8). Neither C nor Q is 10 % narrower than N on even one day
(C: 2.9 % to 5.1 % narrower; Q: 3.5 % to 17.7 % wider), so **N ships**: prediction ± 2.0 min for about 80 % coverage.
Per-day coverage (N): 2023-06 0.823, 2023-08 0.846, 2024-06 0.808, 2024-08 0.877, 2025-02 0.773, 2025-06 0.889,
2026-10 0.769, 2026-11 0.709.
Read with care:
- The error size hardly depends on the predicted minutes (the bands of C are almost the same width), so there is
  little for C to gain. A constant ± 2 min is a fair summary of how Model 1 errs.
- **Coverage falls on the newest days** (0.77 on 2026-10, 0.71 on 2026-11; C was 0.696, below the 0.70 floor on
  the last day). The error drifts upward over time, as the learning curve also suggested. A range calibrated on the
  past under-covers the future, so any shipped range needs a live coverage check in the monitor.
- The 10 % bar and the other thresholds were fixed before the run and were not changed.
Next: step 4 (add `eta_lo` / `eta_hi` = prediction ∓ the half-width to `skywatch.stream.predictions`, show it in the
App and briefing, add live coverage to the monitor) needs its own review before any change to a shipped table.
