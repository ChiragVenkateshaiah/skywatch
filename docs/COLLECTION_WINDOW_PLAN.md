# Collection window plan (weekly live data) — PLAN ONLY, nothing built, nothing run (2026-12-31)

User decision (2026-12-30): **one window a week**, track the quota, first window not scheduled until the stale-aircraft fix and a run-ledger slot exist. This plan makes that concrete and lists what still needs your decision.

## 1. Why windows at all
No live data has been collected since 2026-12-01 (the poller is deliberately paused), so everything the App shows is a stored December replay. A window is a short, planned burst of live collection that feeds:
- **live range coverage** (the monitor's live check needs at least 200 scored landings with known outcomes; `predictions_scored` has 4 rows today);
- **M3 Gate C** (precision and recall of the warning on real traffic; the frozen bar needs at least **7 days** of forecast runs with actual counts);
- **a real live demo** (the redesigned App with fresh data).

## 2. The constraint that shapes the design: the run cap
The poller job is **scheduled every 5 minutes**; each run is one 4.5-minute burst. Unpausing it for a 4-hour window would create about **48 job runs** (about 132 for 11 hours), against a cap of **10 runs per 7 days**. Whether scheduled runs count or not is your call, but the cap exists to protect the Free Edition quota, and 48 starts would spend it. So **the design avoids the schedule**:

| Piece | How | Runs |
|---|---|---|
| **Collect** | **one** long poller run: the existing `src/poller.py` already loops for `poll_seconds`; ask for about 4 hours (14,400 s) in a single run, polling every 15 s, about 960 polls, about 960 small JSON files | **1** |
| **Process and score** | **one** chained job after the window: Bronze/Silver pipeline → Gold → as-of scoring of Model 1 and Model 2 → checks. A new job; the existing demo-refresh chain **resets the live tables** (`reset: "true"`, baked at deploy), so it cannot be reused as is | **1** |
| **Total** | | **2 per window** (the ledger would show the poller run and the processing run) |

At one window a week that is 2 of the 10 runs, leaving 8 for experiments and promotions.

## 3. Why "as-of" scoring (and what it is not)
The old chain scores **once, at the end**. Those predictions have no outcomes (the aircraft land after collection stopped), so they cannot test coverage or the warning. Scoring every 10 minutes **live** would mean many more job runs.
Instead, after the window, **one run reconstructs the scoring as of each moment**: for each time T (every 10 minutes), score each aircraft's latest report at or before T with the champion (the same logic as `score_eta`, with the 1-minute freshness window and an as-of cut-off instead of "newest"), and build Model 2's forecast as of T. Gold is built per snapshot and per minute, so what it knows at T does not depend on later data (to be verified with a test before relying on it).
- It gives about **16 scoring times × about 53 aircraft ≈ 850 predictions** per window, with their real outcomes from the same window.
- **It must be labelled "window replay on live data (as-of reconstruction)"**, never as live scoring. It is written to **separate tables** (for example `skywatch.ml.window_predictions`, `window_demand_forecast`), not to the tables the App reads. The App's own picture is unchanged by it.
- Honest limit: predictions at 53 aircraft × 16 times are **not independent** (the same aircraft appear repeatedly). Coverage should be reported on **one prediction per landing** (for example the one closest to 20 minutes before touchdown), so "n" means distinct landings (about 200 to 260 per window). That matches the 200 bar after one window, only just.

## 4. When: evidence for the hours (read-only, 38 usable replay days)
KATL touchdowns per UTC hour (mean per day): 12h 77, 13h 67, 14h 50, 15h 48, 16h 54, 17h 62, **18h 68, 19h 65, 20h 66, 21h 61, 22h 71, 23h 83**, 0h 67, 1h 59, 2h 36; the quiet trough is 3 to 8 UTC (under 25 an hour).
**Proposal: poll 19:00 to 23:00 UTC (about 263 touchdowns on an average day)**, within one UTC day (US Eastern about 14:00 to 18:00 in winter, 15:00 to 19:00 in summer). As-of times from 19:30 to 22:00 so every prediction has an hour of outcomes before collection ends. Based on replay days, not live traffic; the first window will show whether live traffic matches.

## 5. Preconditions (none done)
1. **Deploy the freshness fix** (`feat/fresh-aircraft`, 20 → 1 minute) from a merge that contains every deployed resource. (Not a run.)
2. **Build offline, with tests:** the as-of scorer for Model 1 and Model 2; a causality test (scoring as of T with later rows deleted gives the same answer); the processing job; a one-off long poller run (poll duration passed as a run parameter, since the job bakes it at deploy); data checks (cadence by day, whole-second timestamps, replay labels).
3. **Ledger slots:** 2 free runs in the window the first window falls in. **Today 2 of 10 remain, and you chose to keep them for one combined step**, so window one realistically starts **after 2027-01-06 08:00 UTC** (the next 7-day window).
4. **A stop rule:** the poller job gets a timeout of the window plus margin, one concurrent run, and a note on how to cancel the run if the quota looks wrong.

## 6. Quota tracking (what we do not know)
The Free Edition daily compute allowance is **unknown**; a 4-hour serverless notebook is the longest single run this project has done. The ledger counts runs, not compute time, so each window adds a line: **start and end time, run minutes, and any refusal or hold**. The first window is the measurement. **I would not schedule window two until you have seen window one's cost.** If a hold appears, collection stops and the plan is revisited (a shorter window, or two shorter ones).
A risk to note: a 2026-12-27 to 12-30 job-trigger hold had no known cause; a long run could trigger something similar.

## 7. What each window must produce (read back after, not assumed)
- files landed (about 960) and polls with errors; Bronze/Silver/Gold row counts for the window; cadence check (gaps per aircraft);
- about 16 as-of scoring times in `window_predictions`, with the model and width version, labelled;
- a coverage report on one prediction per landing: n, coverage against the 80 % target, the 70 % floor, per-hour and per-distance cuts, and **n stated next to every rate**;
- a Model 2 as-of forecast table and the actual 15-minute counts for the same bins (for Gate C);
- the ledger lines and the run minutes.

## 8. How long until the bars can be judged (one window a week)
| Bar | Needs | At 1 window a week | At 2 a week |
|---|---|---|---|
| Live range coverage (n at least 200 landings) | about 200 distinct landings | **after window 1** (about 260 landings, if the window goes to plan) | after window 1 |
| M3 Gate C (at least 7 days of forecast runs with actuals, frozen bar) | 7 distinct days | **about 7 weeks** | about 3.5 weeks |
| Range check on new unseen days (acceptance step C for v14) | a few new days | 2 to 3 weeks | about 1.5 weeks |
Many as-of runs within one window do **not** make 7 days: the bar is about different days (different weather and traffic), and I will not redefine it to fit.

## 9. Decisions for you
1. **Window shape:** 4 hours at 19:00 to 23:00 UTC as proposed, or a different length or hours?
2. **Weekly or twice weekly:** one a week keeps 2 of 10 runs a week but Gate C takes about 7 weeks; two a week halves that and uses 4 of 10 runs.
3. **Do scheduled runs count against the cap?** The design avoids the question (no schedule); say if you would rather use the existing schedule instead.
4. **Where as-of rows go:** separate tables (recommended: no effect on the App) or the live tables with a label column (a schema change the App reads)?
5. **Build now (offline, no runs)?** The as-of scorer, the processing job and the tests would be built and reviewed before any run, as with Gate B.

## 10. Progress: built offline (2026-12-31, user: "build it offline"), NOT run, NOT deployed
Branch `feat/window-asof` (`345b23e`, from `feat/fresh-aircraft`). Nothing ran on the workspace as a job; the ledger is unchanged (8 of 10).
**What exists**
- `src/lib/window_asof.py`: the as-of times (default 16 for a 19:00 to 23:00 window: 19:30 to 22:00 every 10 minutes), the Model 1 query as a builder, Model 2's slot/weekday/context rules, matching predictions to touchdowns, one prediction per landing, the coverage summary with n beside every rate, Model 2 against actual counts, and the Model 2 validity rule below.
- `src/lib/window_checks.py`: expected polls, poll health (completeness and error share), cadence per aircraft with the sub-second share.
- `src/window_asof.py` (notebook): print-only by default; with `write=true` it writes **three separate tables** (`window_predictions`, `window_demand_forecast`, `window_predictions_scored`) in `skywatch.ml`, replacing only this window's rows; every row and every printed line carries `window_replay_live_asof`. It never touches `predictions`, `demand_forecast` or any alias.
- `resources/skywatch.collectwindow.job.yml` (`skywatch_collect_window`): ONE long poller run, duration a run parameter (default 14,400 s), timeout 17,100 s, no schedule.
- `resources/skywatch.windowprocess.job.yml` (`skywatch_window_process`): pipeline, then Gold (serving mode, no reset), then the as-of notebook; parameters `window_start`, `window_end`, `write` (default false), `gold_hours` (default 24); no schedule.
**Checks**
- 66 new tests (suite 443 on the branch; 731 in the full trial merge with every other branch, `ruff` clean, `bundle validate` OK). Mutation checks: about 60 deliberate breakages across the library, the notebook and the two job files; every survivor found was a real gap and now has a test (tie-break order, the exact-90-minute boundary, the half-second jitter tolerance, the distance-cut boundaries, a literal table name sneaking into a write, one of two UTC conversions).
- **Causality is tested, not assumed:** on a real local Spark frame, scoring as of T on the full table equals scoring on a table truncated at T. The Gold columns that look ahead (`seg_n_reports`, `seg_start_ts`, `seg_end_ts`) exist, and a test pins that **none of Model 1's 18 features and none of its scoring filters reads them**.
- The as-of query equals `score_eta`'s query exactly when no time is given (a test compares the two texts, so if `score_eta` changes this fails).
- **Read-only check on the real tables:** the query as of 2026-12-01 19:34 UTC returned 108 aircraft, one row each, every latest report within a second of T, inbound count 108 (consistent).
- A `bundle plan` of the full merge: **3 to add** (`skywatch_collect_window`, `skywatch_window_process`, `skywatch_m3_replay_report`), **3 to change** (`demo_refresh`, `experiment` back to its default spec, `score_eta` to the 1-minute window), **0 deleted**.
**Findings that change the plan**
1. **Model 2 needs real context.** Its input is the day's completed 15-minute bins and the champion blends the last 4 into its first two steps. A window has data only from its own start, so before that the bins are empty, not zero arrivals. Rule built and tested: Model 2 is reconstructed only from **2 hours after the window start** (8 bins). For 19:00 to 23:00 that is 21:00 to 22:00, **7 as-of times**, not 16. Model 1 has no such wait. Consequence for Gate C: a 4-hour window gives 7 forecast runs of Model 2, and a longer or earlier-starting window gives more (for example 17:00 to 23:00 would give 13). That is a window-shape decision for you (decision 1 below).
2. **More predictions than estimated:** at 19:34 UTC on a replay day there were 108 inbound aircraft, not about 53 (the day average includes the quiet night). A busy-hour window is likely 1,000 to 1,800 predictions; distinct landings stay about 250 or more, so the n of 200 is realistic.
3. **Gold in serving mode rewrites everything from the cutoff.** Processing a window the next day needs `gold_hours` to reach back to the window start; the default 24 does, a 36-hour wait does not. The job says so.
4. **Bronze/Silver late-data risk is unverified.** The incremental pipeline has a watermark that dropped older data in an earlier load. A 4-hour window processed in one go should be in order, but the first window must check Silver row counts against the polls collected (the notebook reports Gold snapshots against expected polls; a Silver-level count is to be added after seeing a real run).
5. **Windows must lie inside one UTC day** (Model 2 works on the day's bins); the notebook refuses a window that crosses midnight.
**Not verified (cannot be offline)**
- The notebook and the two jobs have never run (including the long poller run: whether adsb.lol tolerates 4 hours at 15 seconds is unknown), nor has `%run ./demand_lib` with this notebook. A first end-to-end run is the test; the sensible first step is a **1-hour trial** (`--params poll_seconds=3600`, then process with a window of one hour; the as-of rule then gives only a couple of Model 1 times and no Model 2) to see cost and errors before a 4-hour window.
- The daily compute allowance and what a 4-hour serverless notebook costs.
**Next:** a decision on the window shape (Model 2's two-hour wait makes a longer window worth considering), then a deploy from a merge that contains every deployed resource, then a 1-hour trial in the next ledger window (after 2027-01-06 08:00 UTC, or sooner if you spend the 2 reserved runs this way).

## 11. Decisions (2026-12-31, user)
- **Decision 1 (window shape): keep 4 hours, 19:00 to 23:00 UTC, for now; lengthen only if required.** Consequence accepted: Model 2 gets 7 as-of times per window (21:00 to 22:00), Model 1 gets 16. If Gate C needs more Model 2 runs per window, the first thing to change is an earlier start (for example 17:00), not a new design.
- **Decision 5 (build offline): approved and done** (section 10).
- **Not asked, so not decided (defaults in force, change them by saying so):** decision 2 (one window a week; two a week would halve the time to Gate C and use 4 of 10 runs a week), decision 3 (no schedule: the design avoids the question of whether scheduled runs count), decision 4 (the as-of rows go to **separate tables**, which is how it was built; writing them into the live tables with a label column would be a schema change the App reads and is not built).
- **Still needed before any window:** a deploy from a merge that contains every deployed resource, a ledger slot (2 runs per window; 2 of 10 remain and are reserved for the combined step), and a 1-hour trial first. None is scheduled.

## 12. Correction (2027-01-02): Model 2 in the window adds no live information
Finding 1 of section 10 (Model 2 needs real context, valid from 2 hours in) is **right only for a context-using forecaster**. The served champion is a (weekday, slot) climatology (`mode: climatology`) that never reads the context values (`docs/GATE_C_BACKTEST_2027-01.md`), so the as-of Model 2 rows of a window are a lookup of the same profile and carry no live information. **The window's value is Model 1** (range coverage and accuracy on live data, as-of scoring); the Model 2 part can stay (it is cheap) but should not be presented as evidence about live forecasting. If Model 2 is replaced by a forecast that uses Model 1's predicted touchdowns, the two-hour context rule and this note must be revisited.
