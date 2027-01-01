# SkyWatch run ledger

Hard cap (user, 2026-12-30): **10 workspace job runs per rolling 7 days**, counted from 2026-12-30 08:00 UTC. A run is logged here **before** it starts.
Not counted: read-only SQL and REST calls, `bundle validate`, `bundle deploy`, a trigger the workspace refuses (it starts nothing; it is logged as a refusal), and runs the user starts.
Counted: every job run I start, print-only or not.
At the cap I stop, say so, and wait for a decision.

## Before the cap (not counted, recorded for the record)
2026-12-28 to 2026-12-30 07:39 UTC: 11 runs started by me (replay coverage x2, ops briefing, chat setup x4, score_eta x1, gold day quality x2, filtered train_eta x1)
and 1 by the user (app keepalive). The filtered `train_eta` run (id 261160957228537, started 07:39, finished 08:13 UTC, `SUCCESS`) was approved before the cap and is not charged. It registered challenger **v13** (tags: day_filter=usable, test_date 2026-09-01, test MAE 1.063; the champion v9 has 1.139).

## Window: 2026-12-30 08:00 UTC to 2027-01-06 08:00 UTC (cap 10)
| # | Time (UTC) | Job | Purpose | Result |
|---|---|---|---|---|
| 1 | 2026-12-30 08:14 (run 272520386828078) | `skywatch_promote_eta` (apply=false, dry run) | gate for the filtered retrain: challenger v13 (day_filter=usable) vs champion v9 | `SUCCESS`; gate **PASS**: overall MAE 1.063 vs 1.139 (+6.7 %), `promotion_audit` row written, `applied=false`, champion still v9 |
| 2 | 2026-12-30 08:3x | `skywatch_train_eta` with `day_filter=all` (control) | same data and test day as v13, all days; it moved `@challenger` from v13 to the new version v14 (v13 stays as a version) | run 391829146943226, 10:02 to 10:35 UTC, `SUCCESS`: **v14, test MAE 1.061** (day_filter=all) vs v13 1.063 (usable) |
| 3 | 2026-12-30 10:35 | `skywatch_promote_eta` (apply=false, dry run) | gate for the control v14 (day_filter=all) vs champion v9 | `SUCCESS`; gate **PASS**: overall MAE 1.061 vs 1.139 (+6.9 %), audit row written, `applied=false`, champion still v9 |
| 4 | 2026-12-30 14:11 (run 198639534454249) | `skywatch_calibrate_crossfit` (print-only, write=false) | cross-fit range width for v14 (`@challenger`); acceptance: coverage of v14 on 2026-09-01 at least 70 % | `SUCCESS` in 7 min: **half-width 2.009 min; check coverage 85.3 % on 2026-09-01; accepted=True; written=False** |
| 5 | 2026-12-31 (logged before start) | `skywatch_publish_model_card` (`write=true`) | publish the champion and challenger model-card rows to `skywatch.ml.model_card` for the App's Model performance page (App redesign deploy step 2); changes no model, alias or prediction table | run 80454687048714, `SUCCESS` in 0.5 min: **wrote 2 rows** to `skywatch.ml.model_card` (champion v9: MAE 1.139, baseline 5.847, gate PASS; challenger v14: MAE 1.061, baseline 5.847, gate PASS, day_filter=all); read back by SQL |
| 6 | 2026-12-31 (logged before start) | M3 Gate B (`scripts/m3_gate_b.py`: setup, create-alert, 35 min overload, switch to quiet, 2 more evaluations, cleanup) | replayed overload through the real alert chain; frozen bar: an email arrives; exactly 2 emails in 35 min (start and one 30-min reminder), then 0 on the quiet replay; test objects `m3_gate_b_*` only, `demand_forecast` never touched; about 55 min warehouse, about 12 alert evaluations, 2 emails to the workspace user's own address | alert 219708558088257, 10:17 to 11:07 UTC, test objects cleaned up and verified gone. State history as designed (TRIGGERED 10:20 to 10:55, OK at 11:00 and 11:05). **Email 1 arrived 10:20; email 2 (30-min reminder) did NOT arrive: Gate B is a MISS, cause unknown** (details in `docs/M3_WARNING_PLAN.md` on `feat/m3-gate-b`). Two build defects fixed on the first live calls |
| 7 | 2026-12-31 (logged before start) | `skywatch_experiment` with spec `m1_smoothing` (deployed from `deploy/smoothing`) | smoothing experiment: B vs S180 vs S300, 8 held-out days, 3 seeds, 9 fits; frozen rule: S180 beats B by at least 2 % mean MAE and wins on at least 6 of 8 days; S300 report-only; spec hash `06f1b2844685f741`; writes `skywatch.ml.m1_smoothing` and `ml.experiment_runs`, changes no model, alias or prediction table | run 491863850449807, `SUCCESS` in 2.5 min; 72 rows in `skywatch.ml.m1_smoothing`. **NOT CONFIRMED** by the frozen rule: S180 won 4 of 8 days, mean gain +0.1 % (needed 6 of 8 and +2.0 %); S300 (report-only) +0.12 %. Seed noise about 0.005 min per day, as large as the daily gaps. Smoothing does not help Model 1; details in `docs/SMOOTHING_PLAN.md` on `feat/m1-smoothing-impl` |
| 8 | 2026-12-31 (logged before start) | `skywatch_calibrate_crossfit` (`write=true`) | write the cross-fit range width for v14 (`@challenger`) to `skywatch.ml.eta_interval`; it recomputes the cross-fit (about 7 min) and appends ONE row only if check-day coverage on 2026-09-01 is at least 70 % and v14 has no row yet; previously print-only (half-width 2.009 min, coverage 85.3 %, accepted); changes no model, alias or prediction table | run 857919287284839, `SUCCESS` in 7.2 min: **half-width 2.009 min; check coverage 85.3 % on 2026-09-01; accepted=True; written=True**. Read back: `skywatch.ml.eta_interval` now has v9 (2.2765, replay 77.7 %) and **v14 (2.0093, target 0.8, check 0.8529, source `crossfit_calibration`, 2026-12-31 18:45 UTC)**. Aliases unchanged: champion v9, challenger v14 |
| 9 | 2027-01-01 (logged before start) | `skywatch_calibrate_crossfit` print-only, `model_alias=champion` (v9), `bands=true`, `write=false`, `bands_rule_approved=false`, test day 2026-09-01 | fit widths per band of predicted minutes on the out-of-fold errors and check them per band on the test day against the user-approved floor-only rule (overall and every band with at least 200 rows at least 70 %); about 7 min; writes NOTHING; changes no model, alias, width or prediction table (deployed from `deploy/bands`) | run 718550897958207, `SUCCESS` in **1.8 min** (estimate was 7): v9 constant cross-fit half-width 2.025 min (check 83.2 % on 2026-09-01, accepted); **band widths 0.79 / 1.48 / 2.31 / 2.99 min** from 896,868 out-of-fold errors; check on 2026-09-01 per band **80.5 / 83.4 / 85.2 / 82.9 %** (n 4,519 / 5,153 / 9,655 / 3,254), overall 83.5 %: **ACCEPTED under the approved floor-only rule**, no band above 90 %. Nothing written. Reproduced locally from the replay data with exact parity |

**Used 9 of 10** (1 left; window to 2027-01-06 08:00 UTC). Decision 2026-12-31 (user): **hold at v9**, no promotion now; the 2 remaining runs are kept for one combined step (promotion if approved, the freshness fix taking effect, and the first collection window) after the user has seen the redesigned App. Deployed since the window opened: not job runs.


## Run minutes (added 2027-01-01, from the job API; the cap counts runs, quota is compute)
| # | Job | Minutes |
|---|---|---|
| 1 | promotion dry run (v13) | 1.1 |
| 2 | `train_eta` control (v14) | 32.6 |
| 3 | promotion dry run (v14) | not read (a dry-run gate like #1) |
| 4 | cross-fit, print-only | 6.8 |
| 5 | publish model card | 0.5 |
| 6 | M3 Gate B (driver script, SQL alert, about 12 evaluations) | about 50 wall clock (warehouse, not a job run) |
| 7 | smoothing experiment | 2.5 |
| 8 | cross-fit, write | 6.9 |
| 9 | cross-fit with bands, print-only (v9) | 1.8 |
Known job runs total about 50 minutes. A 4-hour collection window is 240 minutes in one run: the first window is the measurement of what that costs. Add a minutes line to every new entry.

## Decision 2027-01-01 (user): hold the bands write until the window resets
The print-only bands check (run 9) is accepted; the write (`write=true bands_rule_approved=true`, about 2 minutes) waits for the window that opens **2027-01-06 08:00 UTC**, when 10 fresh runs are available. One run (10) stays unused in this window. Nothing user-visible changes before then. Sequence in `docs/NEXT_WINDOW_PLAN.md`.
