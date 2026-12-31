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
| 7 | 2026-12-31 (logged before start) | `skywatch_experiment` with spec `m1_smoothing` (deployed from `deploy/smoothing`) | smoothing experiment: B vs S180 vs S300, 8 held-out days, 3 seeds, 9 fits; frozen rule: S180 beats B by at least 2 % mean MAE and wins on at least 6 of 8 days; S300 report-only; spec hash `06f1b2844685f741`; writes `skywatch.ml.m1_smoothing` and `ml.experiment_runs`, changes no model, alias or prediction table | pending |

**Used 7 of 10** (window to 2027-01-06 08:00 UTC). Next planned: write the width row if approved (1 run), then M3 Gate B, then the smoothing experiment.
