# Zero-run analyses (2027-01-01): what the existing replay data says about the range, the non-landers and the cost of runs

Read-only SQL on the warehouse plus local scoring; **no job run, ledger unchanged (8 of 10)**. Motivated by the Opus brainstorm (`docs/BRAINSTORM_2027-01.md`, ideas 1, 2, 3, 16). Scripts: `analysis/zero_run_2027_01/`. Everything is **replay data** (no live traffic exists since 2026-12-01).

## 0. Parity first
Rebuilt the replay check locally: the same 72,742 rows of 2026-10-01, 11-01 and 12-01 (same filters as `replay_coverage.py`), scored with the exported champion (v9, from its Volume file), stored half-width 2.2765. It reproduces the published numbers exactly: pooled **0.7766**, per day **0.779 / 0.705 / 0.833**. So what follows uses the real model and the real rows.

## 1. The constant width is right on average and wrong almost everywhere (idea 1)
Coverage of the stored width by **predicted minutes to touchdown** (what the user sees next to an aircraft):
| Predicted time to touchdown | rows | pooled | 10-01 | 11-01 | 12-01 | width that would give 80 % (pooled) |
|---|---|---|---|---|---|---|
| 0 to 5 min | 14,689 | **94.2 %** | 94.5 | 93.3 | 94.8 | 0.90 min |
| 5 to 10 | 17,365 | 83.7 % | 85.6 | 75.3 | 89.4 | 1.98 |
| 10 to 15 | 14,653 | 76.2 % | 76.8 | 64.5 | 84.9 | 2.61 |
| 15 to 25 | 25,839 | **65.2 %** | 64.8 | 56.6 | 72.1 | 3.39 |
| 25 to 40 | 196 | 56.6 % (small n) | 42.9 | 63.5 | 67.9 | 4.48 |
- The 77.7 % is an average of a range that is **too wide when the aircraft is about to land (94 %) and too narrow when it is 15 to 25 minutes out (65 %)**, below the 70 % floor exactly where most predictions are made. The width an 80 % range needs grows roughly in step with the predicted time (0.9 min at 0 to 5, 3.4 at 15 to 25).
- **One prediction per landing**, the one made closest to 20 minutes before touchdown (3,239 landings): coverage **69.0 %** (0.684, 0.630, 0.741). That is what a user looking at an aircraft 20 minutes out experiences, against the 77.7 % headline, which is dominated by rows near touchdown.
**Leave-one-day-out** (width fitted on two days, tested on the third; 80 % target; 3 days only):
| | coverage (mean of 3 days) | mean interval width (min) | interval score (lower is better) |
|---|---|---|---|
| constant width | 0.794 | 4.98 | 9.73 |
| **width by predicted-time bucket** | 0.793 | **4.83** | **9.31** |
Same overall coverage, 3 % narrower intervals, 4.4 % better interval score, and per-bucket coverage far closer to 80 % (held-out 2026-12-01: 0.84 to 0.93 across buckets instead of 0.71 to 0.96). On the hard day (2026-11-01) neither reaches 80 % (0.698 constant, 0.677 bucketed): **the day effect dominates** (the 80 % width is 2.03 min on 12-01 and 3.18 on 11-01).
**Verdict on the brainstorm bars:** idea 1 "bucketed widths beat the constant" **supported** (modestly on the score, clearly on calibration by bucket; n is 3 days). Idea 2 "day spread under 2 points would make the method adequate": the spread is **12.8 points**, so it is **not** adequate; "80 %" cannot be claimed from 3 days, and the row count (72,742) overstates the evidence: there are **3 days and 3,239 landings**.

## 2. Aircraft that will not land (idea 3)
2026-12-01, 284 scoring times, fresh aircraft (latest report at the newest snapshot, or 1 minute older), classified by what their track does in the next 90 minutes. Landing rates reproduce the earlier check (56.8 % within 25 nm, 25.5 % at 25 to 60 nm).
| Outcome (within 25 nm, n = 3,349) | share |
|---|---|
| lands at KATL (touchdown recorded) | **56.8 %** |
| came within 5 nm (or grounded near) with **no touchdown recorded** | 9.4 % |
| came within 15 nm, then went away (hold, divert, pass) | 21.0 % |
| track ended beyond 15 nm (left coverage) or no later report | 10.8 % |
| stayed beyond 15 nm (overflight or another airport) | 2.0 % |
(At 25 to 60 nm: 25.5 % land; 41.7 % track ends beyond 15 nm; 16.0 % within 15 nm then away; 9.4 % stay beyond; 7.0 % near with no touchdown.)
Within 25 nm, landing share by **altitude**: below 3,000 ft 51.9 % (n 1,614); 3 to 6,000 ft 69.5 % (630); **6 to 12,000 ft 94.9 %** (633); **12,000 ft and above 5.5 %** (472). By **heading error**: within 20 degrees 69.6 % (1,689); 20 to 45 degrees 50.6 %; 45 degrees or more 36.7 %.
- **Reading:** a simple rule (drop aircraft at or above 12,000 ft within 25 nm) removes 14 % of the rows and lifts the landing share from 56.8 % to about 65 %, but **no simple rule reaches 95 % precision**: the hard group is the low one (below 3,000 ft, almost half of all near aircraft, only about half land). So the brainstorm's "ship a rule and skip the model" bar (95 % at 90 % recall) is **not met**; a landing-probability model has room to add value, and a cheap altitude rule is a free first improvement for "Inbound now".
- **Possible label gap: REVIEWED AND REFUTED (2027-01-01, `docs/NONLANDER_REVIEW_2027-01.md`).** The 9.4 % (came within 5 nm, no touchdown recorded) is mostly overflights at altitude (87 % of 434 such segments on 2026-12-01) plus departures and ground movements (12 %); 0 segments end low near the airport, the signature of a missed landing. Arrival counts are **not** shown to be undercounted. The earlier sentence here ("arrival counts biased low") is withdrawn for that day; one day, rule-based, no ground truth.
- **Not verified:** "other airport" and "pass" are my heuristic labels; there is no airport list in the data. The split is indicative, not a count of causes. One day only.
- **Effect on what users see:** "Inbound now" counts every inbound-flagged aircraft; roughly 4 in 10 within 25 nm will not land at KATL.

## 3. The ledger counts runs, but quota is compute (idea 16)
Actual durations (job API, read-only): #1 promotion dry run 1.1 min, #2 retrain 32.6, #4 cross-fit print-only 6.8, #5 model card 0.5, #7 smoothing experiment 2.5, #8 cross-fit write 6.9. (#3 was a dry-run gate like #1; #6 Gate B was a driver script plus a SQL alert over about 50 minutes of wall clock, with a warehouse and 12 alert evaluations, not a job.) **Known runs total about 50 job-minutes.**
The planned collection window is one poller run of **240 minutes**, about **five times** everything above, and counts as one run. The cap as written encourages bundling and does not track what the free quota is actually spent on. Proposal (needs the user's rule change, not done): keep the run cap, and **add "run minutes" to the ledger** and read the workspace usage after the first window before setting a minute budget. The first window is the measurement either way.

## 4. What I would do with this (proposals, not done; nothing is changed yet)
1. **Bucketed range widths** (by predicted time to touchdown). The leave-one-day-out result is modest on 3 days; the right calibration uses many days. The cross-fit already produces out-of-fold errors for every training day, so extending `calibrate_crossfit` to fit and check bucketed widths on **many days plus a held-out check day** is the honest test. Cost: offline build now; one workspace run (about 7 minutes) to compute, in the next budget. Until then **say in the App that the range is less reliable beyond about 15 minutes out** (zero-cost wording), and do not claim 80 %.
2. **Report coverage per day and per landing**, not per row (the row count gives false confidence), in the model-health panel and any post.
3. **An altitude filter for "Inbound now"** (and optionally the arrivals table) and a labelled count of "will likely not land", after reviewing the 9.4 % with no touchdown.
4. **Review the 9.4 %**: sample 20 such tracks offline (zero-cost) to see whether they are go-arounds or missed detections, before trusting touchdown counts as truth for Model 2 and Gate C.
5. **Add run minutes to the ledger** now (done below for the known runs).
## Caveats
Three check days and one aircraft-behaviour day; replay data; v9 only (v14's model is not exported to a Volume, so its bucket calibration is untested); the local scoring mirrors `eta_features` and reproduces the published coverage exactly, which is the parity test; interval score uses alpha 0.2.

## 5. Follow-up (2027-01-01, user: "go ahead"): bands built offline
Branch `feat/range-bands` (`a58c64a`), plan `docs/RANGE_BANDS_PLAN.md` on that branch. Built and tested, **not run, not deployed**, ledger unchanged (8 of 10).
- **Reconciled with the earlier frozen result** (`M1_UNCERTAINTY_PLAN` step 3 shipped a constant because bands were only 2.9 to 5.1 % narrower, and that still holds): the earlier rule did not test coverage by predicted time, and its note that error size hardly depends on the predicted minutes does not hold on the v9 check days. A new goal, a new rule, the user's approval needed.
- **The proposed acceptance rule changed after a backtest**: a 70 to 90 % band on one check day rejected well-fitted bands on the easy day; it is now a floor only (overall and every band with at least 200 rows at least 70 %), with over-coverage reported. Leave-one-day-out with this module: bands accepted on 2026-10-01 and 12-01, rejected on the hard day 2026-11-01 (where the constant also fails its overall floor); the constant fails on 10-01 (far band 61 %). Mean interval score 9.29 vs 9.73 (4.5 % better).
- One workspace run (about 7 minutes, `calibrate_crossfit` with `bands=true`) would fit bands on many days of out-of-fold errors and check them on the test day, for the live champion v9 if wanted. It is gated: a write needs an accepted check and `bands_rule_approved=true` (the user's approval of a rule).
- Full merge of every branch: 761 tests, `bundle validate` OK, plan 3 to add / 3 to change / 0 to delete (no new job).

## 6. Result of the bands check on the workspace (2027-01-01, ledger run 9, print-only)
- Deployed from `deploy/bands` (3 jobs created, 4 changed, 0 deleted), then `skywatch_calibrate_crossfit` with `model_alias=champion bands=true write=false`: **1.8 minutes**, `SUCCESS`, nothing written.
- **v9, cross-fitted on 37 days (896,868 out-of-fold errors), checked on its test day 2026-09-01 (22,581 rows):** constant half-width **2.025 min**; band widths **0.79 / 1.48 / 2.31 / 2.99 min** for under 5, 5 to 10, 10 to 20 and 20+ minutes.
- **Per-band check coverage: 80.5 / 83.4 / 85.2 / 82.9 %** (overall 83.5 %): **ACCEPTED** under the approved floor-only rule, no band above 90 %.
- **Independent reproduction** (local scoring of the same day with the same model and the workspace's widths): per band 0.805, 0.834, 0.852, 0.829, overall 0.8351: exact parity with the notebook.
- **What the constant looks like on the same day and data:** the cross-fit constant 2.025 covers **94.2 / 91.1 / 80.5 / 63.0 %** by band (overall 83.2 %, which is why the existing check accepted it): **it would FAIL the approved band rule** (20+ minutes at 63.0 % is below 70 %). The stored v9 constant 2.2765 covers 95.6 / 92.9 / 84.7 / **68.6 %** (overall 86.4 %): also below 70 % at 20+. Bands are narrower on average (mean full width 3.83 against 4.05 min) and score better (interval score 5.77 against 6.13, 5.9 % better) at about the same overall coverage.
- **Caveats:** one check day (2026-09-01); the day effect is large (the replay days ranged 70.5 to 83.3 % for the constant); the workspace run is v9 only (v14 not run); the check day is the same day used by the constant's acceptance, and it was not used to fit the bands.
- **Next (not done):** a write (four rows in `eta_interval_band`, a second run with `write=true bands_rule_approved=true`) and then the next `score_eta` run would show the bands. Nothing changes for a user until both happen. The App caption must be updated to match before that.
