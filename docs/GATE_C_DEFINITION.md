# Gate C definition (APPROVED 2027-01-02): what counts, written before any window runs. Nothing run.

Frozen text this refines (`docs/M3_WARNING_PLAN.md` section 5): *Gate C, real history: precision, recall, false alarms per day, once at least **7 days** of forecast runs with actual counts exist; **report only**; fewer than 7 days is written as "insufficient data".* Nothing below loosens that; it defines the words "forecast runs", "days" and "overload", and splits the gate in two, as the Opus review suggested (`docs/BRAINSTORM_2027-01.md` ideas 11 and 22).

## Two gates, two questions
- **C1, does the chain work on live data?** A weekly window (`docs/COLLECTION_WINDOW_PLAN.md`) runs end to end: the poller run completes with at least 90 % of the expected polls and a low error share; Bronze to Gold builds; the as-of scorer writes its three tables; the coverage report states n beside every rate. **No skill claim.** Passes or fails on plumbing alone.
- **C2, does the warning have skill?** The frozen rule's precision, recall, false alarms per day and lead time against the actual counts. **Report only**, as frozen.

## What counts as a "forecast run" and a "day" for C2 (three sources, never merged)
| Source | What it is | Label in every table and sentence |
|---|---|---|
| **Live** | Model 2 forecasts written in real time by the scheduled scorer (`demand_forecast`), with actual counts from data collected afterwards | "live" |
| **Window replay on live data** | Forecasts reconstructed after a window for each as-of time from data collected at or before it (`window_demand_forecast`) | "window replay on live data" |
| **Historical replay** | The same reconstruction on the 91 backfilled days; Model 2's climatology was fitted on days that include these, so it is **in-sample** and optimistic | "historical replay, in-sample" |
A **day** is one distinct UTC day within one source. C2 reports a rate for a source only once that source has **at least 7 distinct days**; fewer is "insufficient data", as frozen. Days from different sources are **never added together**, and the as-of reconstruction is **never called live**. Many as-of runs inside one day do not make more days.
Why as-of counts at all: it has the same information as live (it reads only rows at or before the forecast time, a property the tests check), but not the same operational timing (poll gaps, ingestion delay). It answers "would the rule have worked on live-collected data", not "did it work live".

## What "overload" means and the capacity
- **Overload bin:** a 15-minute bin whose **actual touchdown count** is above capacity (AAR per hour divided by 4). Actual touchdowns are what the airport handled, a **lower bound on demand** (delays flatten the count), so recall against them can only be read as "caught overloads that showed up as counts".
- **The AAR is not known.** The rule's 90 an hour is an assumption. On the 38 usable replay days, actual counts exceed 22.5 in 239 of 3,370 busy bins (7 %) and on every day, and exceed 30 (an AAR of 120) in only 10 bins on 8 days. So a result at 90 mostly measures "ordinary busy bins". **C2 is therefore reported as a sweep over AAR 60, 80, 90, 100, 110, 120 and 130, with n (events) beside every cell, never as a single number.** Any AAR a reader quotes must be the one the user names and sources; otherwise the text says "assumed".
- **Notifications counted:** one per warning start (the reminder was dropped); a warning that ends and returns counts again (`lib/warning_rule.should_notify`).

## What is reported (no threshold, as frozen)
Per source and AAR: number of days, number of overload events, number of notifications, **precision** (true over all judged), **recall** (caught over all overload bins), **false alarms per day**, **median lead time** (minutes from notification to the first over bin), each with its n. Uncertainty: **resample by day** (days are the unit; rows within a day are not independent); with under 7 days no interval is given. The rule's values (4 bins, at least 2 over, stale after 30 minutes) are unchanged, and **no rule value may be changed after seeing a Gate C result** without a new version of the plan.

## What is not claimed
That the warning works on real traffic (only a **live** source of at least 7 days could support that, about 7 weeks at one window a week); that a historical or window replay proves live skill; that 90 an hour is KATL's rate; anything about staffing or gates (SkyWatch has no such data).

## Decisions for the user
1. **Approve the split** (C1 plumbing, C2 skill) and the **three sources kept separate**, with as-of labelled "window replay on live data".
2. **Approve the AAR sweep** as the only way C2 is reported, and who supplies a real AAR if one becomes available.
3. **Run a historical-replay C2 now?** It is zero workspace runs if the forecasts are reconstructed locally from the model artifact (or a small notebook run later), it uses the existing rule code (`lib/warning_rule.replay`), and it would give a first, **in-sample**, clearly labelled reading across 38 days while the live weeks accumulate. It cannot stand in for Gate C.

## Approval (2027-01-02, user: "Approve Gate C definition")
- **Approved and frozen from this date:** decision 1 (the split into C1 plumbing and C2 skill; the three sources kept separate, with the as-of reconstruction always labelled "window replay on live data") and decision 2 (C2 is reported only as an AAR sweep with n beside every cell; a real AAR must be named and sourced by the user). Everything in the sections above (definitions of forecast run, day, overload, notification; what is reported; what is not claimed) is now the written definition. **A change needs a new dated entry here, and no rule value may change after a Gate C result is seen.**
- **Not decided:** decision 3 (run a historical-replay C2 now, in-sample and labelled). It was part of the proposal but the approval did not name it; it waits for an explicit yes. Nothing has been run for it.

## Result of the first historical-replay reading (2027-01-02)
Done after the approval, labelled "historical replay" (in-sample and leave-one-day-out), not Gate C: see `docs/GATE_C_BACKTEST_2027-01.md`. At AAR 90 the rule fired 10 times in 38 days in-sample (23 out of sample) and caught 7 to 10 % of over-capacity bins; at AAR 100 or more it never fired. **Model 2's served champion is a (weekday, slot) climatology that ignores the day's traffic.** This is a reading, not a bar: nothing in the definition changes.
