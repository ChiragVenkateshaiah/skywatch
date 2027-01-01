# Range widths by predicted time to touchdown ("bands"): built offline, NOT run, NOT deployed (2026-01-01)

## 1. The question, and how it fits the earlier frozen result
`docs/M1_UNCERTAINTY_PLAN.md` step 3 (2026-12-11) tested three range methods with a rule written before the run and shipped **N, one constant width**: C (a width per band of predicted minutes) was only 2.9 to 5.1 % narrower than N, short of the 10 % bar on every day. **That verdict stands under its rule.** Two things it did not test, found in `docs/ZERO_RUN_ANALYSES_2027-01.md`:
- The rule judged pooled and per-day coverage and width, **not coverage by predicted time**, which is what a user sees next to an aircraft. On the v9 replay days the stored constant width covers **94.2 %** of predictions under 5 minutes, 83.7 % at 5 to 10, 73.2 % at 10 to 20 and **57.5 %** at 20+ (72,742 rows, 3 days).
- The step-3 note "the error size hardly depends on the predicted minutes" does not hold on these days: the width an 80 % range needs is 0.9, 2.0, 2.8 and 3.8 minutes in those four bands. (Step 3's C arm was 3.5 % narrower than N, and the same 3 % shows up here, so the two results agree on width; they differ on what they measure.)
This is therefore a **new, separately stated goal** (coverage that holds by predicted time), not a reversal, and it needs its own rule and the user's approval.

## 2. Design (all reused or tiny)
- **Bands:** the frozen edges of the earlier plan, (5, 10, 20) minutes, **never tuned on these days** (`lib/intervals.BAND_EDGES`).
- **Widths:** split-conformal 80 % width of the absolute errors in each band (`lib/intervals`), non-decreasing with the predicted time; a band with fewer than 200 rows takes the global width (`lib/range_bands.band_table`).
- **Fitted on the cross-fit's out-of-fold errors** (every usable training day, so many days, not three) and **checked on the registered model on the test day**, as for the constant width (`calibrate_crossfit` with `bands=true`; the default run is unchanged and the constant path is untouched).
- **Stored in a new table** `skywatch.ml.eta_interval_band` (model_version, band, label, lo_edge, hi_edge, halfwidth_min, n, ...). `eta_interval` (the constant) is not changed.
- **Scoring:** `score_eta` uses the bands **only if** this model version has a complete, valid, non-decreasing set of four widths; otherwise the constant path runs exactly as before. It writes the same `eta_lo_min`, `eta_hi_min`, `halfwidth_min` columns (now a per-row width), so the App, the briefing and the live coverage check need no change.
- **Replay check:** `replay_coverage` measures the range that is actually shown (bands if present), not the constant.

## 3. The acceptance rule, as first drafted and as changed after a backtest
First draft: overall at least 70 % and **every band between 70 % and 90 %** on the check day. I backtested it (`analysis/zero_run_2027_01/bands_backtest.py`, leave-one-day-out on the v9 replay days, bands fitted on two days, checked on the third):
| Held-out day | bands, floor only | bands, 70 to 90 % strict | constant (fit on the two other days) |
|---|---|---|---|
| 2026-10-01 | **accepted** (81, 83, 81, 79 %) | accepted | rejected (far band 61 %) |
| 2026-11-01 (hard) | rejected (76, 65, 65, 69 %; overall 67.9 %) | rejected | rejected (overall 69.8 %; far 50 %) |
| 2026-12-01 (easy) | **accepted** (84, 89, 91, 91 %) | **rejected** (two bands at 91.3 % are "too wide") | accepted (far band 73 %) |
A ceiling on one check day mostly measures the day, not the calibration, and over-coverage is conservative. **Changed rule (PROPOSED, not frozen): overall at least 70 % and every band with at least 200 rows at least 70 %; a band above 90 % is reported as "too wide" but does not fail.** The strict variant stays available as a parameter. This is a change made after seeing data, stated here, and it is still only a proposal: **no run may write band rows until the user approves a rule** (the notebook refuses to write unless `bands_rule_approved=true`).
Reading the table honestly: the bands are accepted on 2 of 3 held-out days; the constant also passes the floor-only rule on the easy day, so the floor-only rule does not separate them every time. What separates them is the **interval score** and the **per-band calibration**: leave-one-day-out mean interval score 9.29 for bands against 9.73 for the constant (4.5 % better), mean width 4.82 against 4.98 minutes, overall coverage the same (0.794).

## 4. What this would change for a user
An aircraft 3 minutes out would show a tighter range (about plus or minus 0.9 minutes); one 25 minutes out a wider one (about plus or minus 3.8). Overall coverage stays about the same; coverage by band moves toward 80 %. **The App text must change with it:** the caption "about 8 in 10 landings fall inside it" is only true per band if the bands pass, and the v9 constant's 57 % far-band reading is a reason to say so now (zero-cost wording in the App, proposed separately).

## 5. Cost and what is needed before it can ship
- **One workspace run:** `skywatch_calibrate_crossfit` with `bands=true` (about 7 minutes, the same cost as the constant's). It can be done for the **live champion v9** (its test day 2026-09-01 is a day it did not train on) without waiting for any promotion. Print-only first; a write needs `write=true`, an accepted check and `bands_rule_approved=true`.
- **Approval:** the user approves a rule (floor-only as proposed, the strict variant, or another) **before** the run, as with every pre-registered bar.
- **Then:** `score_eta` picks the bands up on its next run with no code deploy beyond this branch (deploy from a merge containing every deployed resource).
- **Update the App caption** (`lib/range_text.CAPTION`) to match what the bands deliver, with its tests.

## 6. What was built and checked
`src/lib/range_bands.py` (band table, stored-width reader, range maker, per-band coverage, the proposed rule), `lib/range_ship.crossfit_width` returns its aligned out-of-fold predictions and errors (existing keys unchanged), `calibrate_crossfit.py` (opt-in `bands`, `bands_rule_approved`), `score_eta.py` and `replay_coverage.py` (use bands only when complete). **456 tests on this branch** (60 new plus one existing pin updated on purpose: the cross-fit notebook now has exactly two writes, the original constant row and the opt-in band rows behind their own guard); mutation checks on the library, the notebooks and the wiring: every survivor found was a real gap and now has a test (a thin band must take the global width even when its own errors differ; widths must be finite and positive on their own; out-of-fold predictions must stay paired with their errors; a ceiling must be inclusive at exactly 90). `ruff` clean.

## 7. Not verified, not claimed
- **Three check days, one model.** The leave-one-day-out result is a reading from v9's three replay days; v14 was not tested (its model file is not exported).
- **No notebook has run**; the new Spark/MLflow code paths (the band table read in `score_eta`, the band write) are text-pinned, not executed.
- **Day effect is large** (80 % widths of 2.03 to 3.18 minutes across days): bands fix the miscalibration across predicted time, not across days. The live monitor and weekly windows remain the way to see drift.
- Whether bands improve what users decide (a demo story) is a judgement, not measured.

## 8. Decision (2026-01-01, user): "I approve" the floor-only acceptance rule
- **Rule approved:** a band set is accepted on the check day only if overall coverage is at least 70 % **and** every band with at least 200 rows is at least 70 % (integer comparison); a band above 90 % is reported as "too wide" and does not fail. This is the rule in `lib/range_bands.accept_bands` as committed (`a58c64a`); a change needs a new approval and a new entry here.
- **Not yet approved:** the run itself (it would be ledger run 9 of 10, about 7 minutes) and the deploy it needs (the notebook's new `bands` widgets are not on the workspace yet). Both wait for an explicit go-ahead. `bands_rule_approved=true` is to be passed **only** for a write, after a print-only run has shown the numbers.
- **Plan for the run:** (1) deploy from a merge that contains every deployed resource plus `feat/range-bands` (no deletions expected); (2) print-only `skywatch_calibrate_crossfit` for the live champion (`model_alias=champion`, `test_date=2026-09-01`, `bands=true`, `write=false`): about 7 minutes, shows the four widths, the check by band and the verdict; (3) only if accepted and the user agrees, a second run with `write=true bands_rule_approved=true` writes four rows. **That is up to two more runs; only one (the print-only) is budgeted now.** The window has 2 left, reserved for the combined step.

## 9. Result of the print-only run (2027-01-01, ledger run 9, 1.8 minutes, nothing written)
v9, cross-fitted on 37 days (896,868 out-of-fold errors), checked on 2026-09-01: widths **0.79 / 1.48 / 2.31 / 2.99 min**; per-band check coverage **80.5 / 83.4 / 85.2 / 82.9 %** (n 4,519 / 5,153 / 9,655 / 3,254), overall 83.5 %: **ACCEPTED** under the approved floor-only rule. Reproduced locally with exact parity. The cross-fit constant (2.025 min, accepted earlier at 83.2 % overall) covers 94.2 / 91.1 / 80.5 / 63.0 % by band on the same day and **would fail** this rule. The bands are 5.9 % better on the interval score and narrower on average (3.83 against 4.05 min). One check day; v9 only. **A write (ledger run 10, the last of this window) and the next `score_eta` run are still needed before any user sees bands; the App caption must change first.**
