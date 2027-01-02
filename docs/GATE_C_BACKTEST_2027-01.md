# Historical-replay C2 backtest of the warning (2027-01-02): the rule rarely fires, and what it sees is the calendar, not the day

Read-only (SQL on the replay tables, local computation); **no job run, ledger unchanged (9 of 10)**. Source: **historical replay** under the approved definition (`docs/GATE_C_DEFINITION.md`): 38 usable replay days, the real rule code (`lib/warning_rule.evaluate`, `should_notify`, `judge`), an AAR sweep, n beside every rate, intervals by resampling days. **This is not Gate C and cannot stand in for it.** Script: `analysis/zero_run_2027_01/c2_backtest.py`.

## First, what Model 2's served champion actually is (this corrects earlier statements)
The registry says: champion **v3, `mode: climatology`, method `climatological_mean`** (backtest MAE 2.93 arrivals per quarter-hour on 24 days, against 3.43 for the blend with recent traffic and 5.46 for a recent-mean method). In that mode `DemandForecastModel._one` forecasts `profile[(weekday, slot)]` with a Poisson-style spread and **never reads the values of `context`**; only its length sets the start slot. The profile is the mean arrivals per (weekday, slot) over the days in `gold_demand_15m` at training time (24 then; 44 in the table now), built with `to_day_frames`, so a quarter-hour with no touchdown row is skipped, not averaged as zero (quiet slots are biased up; busy slots barely). **So the forecast for a given weekday and time of day is identical whatever happened that day.** I could not download the exact artifact (its storage host is blocked in this session), so everything here evaluates the **method** on the same data and code, not v3's stored numbers.
Earlier descriptions of Model 2 as "blended with recent context" (in briefs and notes) were wrong for what is served: the blend exists in `demand_lib` and lost the backtest. The collection-window note that Model 2 "needs real context, valid from 2 hours in" is also moot for this champion (it is correct only for a context-using variant).

## Method
For every usable day D (weekday w) and every issue slot s (00:00 to 22:45 UTC), the run is `profile[(w, s..s+3)]` (mean and q90 as `_one` computes), evaluated with the frozen rule (at least 2 of the next 4 bins over capacity), one notification per warning start, judged against the **actual touchdown counts** of that day (a bin with no touchdown row is zero). Two profiles: **in-sample** (all 38 days, as the definition says) and **leave-one-day-out** (the evaluated day excluded: the honest out-of-sample reading of the method). Overload bin = actual count above AAR/4 (a lower bound on demand). Lead time = minutes from a notification to the first over bin in its window.

## Result (38 days; "n" is beside every cell)
| Profile | AAR | over-capacity bins (days) | notifications | precision | recall | false per day | median lead |
|---|---|---|---|---|---|---|---|
| in-sample | 60 | 1,223 (38) | 141 | 0.81 (0.76 to 0.86) | 0.18 | 0.71 | 15 min |
| in-sample | 80 | 423 (38) | 69 | 0.80 (0.69 to 0.90) | 0.27 | 0.37 | 30 |
| in-sample | **90** | **239 (38)** | **10** | 0.80 (0.5 to 1.0, tiny n) | **0.07** | 0.05 | 30 |
| in-sample | 100 / 110 / 120 / 130 | 74 (28) / 38 (26) / 10 (8) / 6 (5) | **0 / 0 / 0 / 0** | none | **0** | 0 | none |
| leave-one-day-out | 60 | 1,223 (38) | 138 | 0.76 (0.70 to 0.82) | 0.17 | 0.87 | 15 |
| leave-one-day-out | 80 | 423 (38) | 67 | 0.66 (0.52 to 0.80) | 0.22 | 0.61 | 22.5 |
| leave-one-day-out | **90** | 239 (38) | **23** | 0.61 (0.40 to 0.81) | **0.10** | 0.24 | 30 |
| leave-one-day-out | 100 to 130 | 74 / 38 / 10 / 6 | **0** | none | **0** | 0 | none |
Intervals resample the 38 days (2,000 draws). At AAR 90 (in-sample) the 10 starts fall on only **2 distinct (weekday, slot) points**.

## What this says
- **At the capacity it was designed around (90), the rule fires about once every four days in-sample (10 times in 38 days) and catches 7 to 10 % of the bins that really exceeded capacity. At 100 or more it never fires**, while real over-capacity bins happened on 28 of 38 days at 100 and on 5 to 8 days at 120 to 130. The average profile is smooth and never reaches those levels; the real peaks are single days above the average.
- **The warning is a calendar.** A climatology cannot see that a particular day is busier than usual, so it can only warn at the times that are busy on average (2 weekly slots at 90). **It cannot anticipate a surprise**, which is what a warning is for.
- **Precision is fair when it does fire (0.6 to 0.8), recall is poor, and both depend on an AAR nobody has verified.**
- **Model 2 won its own backtest as a point forecast** (lowest MAE) and is a weak alert driver: a good average is not an early warning.
- Caveats: 38 days (one per month), winter and summer mixed; at AAR 90 only 10 to 23 notifications, so precision there is a guess; actual counts understate demand; in-sample is optimistic by construction (the leave-one-day-out rows are the fairer reading); the method, not v3's exact profile (24 days at training, not 38).

## What it changes
1. **Live Gate C for the current Model 2 would mostly confirm this** (few notifications, low recall). It is still a legitimate out-of-sample test of the climatology on new days, but **weeks of live collection will not turn it into an early-warning system**. The collection window's value is Model 1 (coverage and as-of accuracy on live data), not Model 2: the as-of Model 2 runs are a lookup of the same profile and add no live information.
2. **The design intent in `demand_lib` is the way forward**: "near-term demand (0 to 45 min) comes from aggregating Model 1's live ETAs". A warning fed by **predicted touchdowns in the next hour from Model 1** sees the actual day. Proposed next (offline, zero runs): backtest that on the replay days with the same rule and the same AAR sweep (predicted arrivals per bin from Model 1's ETAs against actual counts), and compare recall at AAR 90 to 130 with this baseline.
3. **Do not turn on a schedule** (still no schedule); the claims page (rows 9 and 10) is updated to say the warning is driven by a climatology.

## Follow-up (2027-01-02)
The proposed next step was run: `docs/FEED_BACKTEST_2027-01.md`. In short: a feed from Model 1's predicted landings has real signal in the first 15 minutes but no clean win as a warning driver with the variants built.
