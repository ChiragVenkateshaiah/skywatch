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
