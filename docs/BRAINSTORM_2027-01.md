# Next-phase brainstorm (2027-01-01): Opus ideas, with what I checked

The user asked for an Opus brainstorm. An Opus subagent worked only from a written brief (it read no repo files and made no workspace calls); its ideas are **model output, not decisions**. Below: the 23 ideas in short, then what I verified read-only (no job runs; the ledger is unchanged at 8 of 10), then my view.

## Ideas (Opus), by theme; CH = it challenges the current plan
**(a) Model 1 and the range**
1. **CH** Range width that varies with predicted time to touchdown (one constant width may over-cover final approach and under-cover far aircraft). 0 runs: coverage by predicted-ETA bucket on the 3 replay days.
2. **CH** Judge coverage **per day**, not per row (errors within a day are correlated; 3 days for v9 and 1 day for v14 cannot separate 77.7 %, 80 % and 85.3 %).
3. Model whether an aircraft will **land at all** (only 57 % of fresh near-airport aircraft did; MAE is computed only on those that landed).
4. Measure how fast Model 1 **goes stale** (train cutoffs 0, 2, 4, 8 weeks before the same test days) before claiming recency as the cause.
**(b) Warning**
5. **CH** Sweep the capacity assumption (AAR 60 to 130) and count the events the rule would label.
6. **CH** Touchdowns are not demand (delays flatten the count); define a pressure proxy.
7. Offer "unusually busy for this hour" (a percentile) as a warning that needs no AAR.
8. Treat an alert as an event with a lifecycle (open, update, close), not a repeating email.
**(c) Data and evaluation**
9. **CH** Redesign the window (4 hours gives one hour of fully scored warnings; 18:00 to 24:00 gives three).
10. Recompute busy hours in local time (the replay spans a clock change).
11. **CH** Decide in writing, before the first window, whether an as-of reconstruction counts as "live forecast runs" for Gate C.
12. Degrade replay to live conditions (thin the reports like the live poller) and see if MAE transfers.
**(d) App, chat, Genie**
13. **CH** Replace near-term Model 2 (first 30 to 45 minutes) with a sum of Model 1's predicted touchdowns.
14. The owner reviews the redesigned App as five timed tasks.
15. Separate chat golden-set failures by type (numeric, documentation, refusal).
**(e) MLOps on a tight quota**
16. **CH** Budget **compute minutes**, not only runs (a 4-hour poller and a 2-minute job both count as one run).
17. Shadow v14 next to v9 on the same window (paired comparison) before promoting.
18. A promotion gate based on days won, not one day's MAE (the v9 to v14 gain is 0.078 min, about 5 seconds, on one day).
**(f) Portfolio**
19. A claims-to-evidence page (each claim: run, date, replay or live, caveat).
20. An article "Five things that didn't work" (smoothing, reminder, chat bar, thin-day filter, stale aircraft).
21. A recorded demo and 5-minute script (the App stops after about 24 hours).
**(g) Plan risks**
22. **CH** Gate C's calendar and sample: seven weeks, possibly no overload events; split into C1 (the pipeline works live) and C2 (the warning has skill).
23. Land the offline work: many unmerged branches and no pull requests is a growing integration risk.

Opus's ranked top 5: AAR sweep with the demand question (5, 6); window shape and the Gate C definition (9, 10, 11, 22); shadow v14 in the first window (17); range coverage by bucket and day (1, 2); near-term forecast from Model 1 (13). Not yet: turning on a schedule or rebuilding the reminder; more Model 1 feature work; Genie v2 or more chat work.

## What I checked (read-only SQL on the replay data; 38 usable days; no job runs)
**Idea 5 / Opus's lead claim: "the overload rule may be unable to fire" at AAR 90 (22.5 per bin): FALSE for the recorded counts, and the real problem is the opposite.**
| AAR (per hour) | bins over capacity (of 3,370 bins with any landing) | days with at least one |
|---|---|---|
| 60 | 1,223 | 38 of 38 |
| 80 | 423 | 38 |
| **90 (the assumption)** | **239 (7 %)** | **38** |
| 100 | 74 | 28 |
| 110 | 38 | 26 |
| 120 | 10 | 8 |
| 130 | 6 | 5 |
Per 15-minute bin (bins with any landing): mean 12.1, median 13, 90th percentile 21, 99th percentile 28, **maximum 36 (an hourly rate of 144)**.
- Reading: at AAR 90 the rule has an event **every day**; the airport lands more than 22.5 in a quarter-hour on 7 % of busy bins. So 90 is below the throughput the airport demonstrably handles; a warning at 90 would fire on ordinary busy periods (a false-alarm risk), not stay silent. Genuinely rare over-capacity (10 bins in 8 days) appears only at about 120 to 130, where Gate C would have few events. **The AAR is the most important unverified number in the warning.**
- Caveat (Opus's idea 6 is fair): these are realised touchdowns, a lower bound on demand; they cannot show true overload.
**Idea 10 (clock change): supported, small for the chosen window.** Touchdowns by UTC hour on single days: the morning ramp starts about an hour later in UTC in winter (for example 11:00 UTC has 66 on 2026-10-01 and 31 on 2026-12-01; 12:00 has 86 and 71), and the late evening bank sits later in UTC in summer. Four single days, noisy. The proposed 19:00 to 23:00 UTC window stays busy in both seasons (Dec 1: 75, 89, 76, 66 per hour; Feb 1 2025: 49, 54, 78, 66). Model 2's climatology is keyed on UTC slot and weekday: **whether it handles the clock change is not checked.**
**Not checked:** ideas 1 to 4, 6 to 9, 11 to 23 are Opus's reasoning, plausible, not verified here. Idea 9's arithmetic (valid Model 2 context only from 21:00, so 4-hour windows give one hour of fully scored warnings) matches the window plan's own finding; it is also in my notes as a known limit.

## My view
- **Agree strongly:** 5 (done above, and it changed the story), 2 (day-level coverage; the evidence for 77.7 % vs 80 % vs 85.3 % is thin), 11 and 22 (decide what counts for Gate C before collecting; split C1 and C2), 17 and 18 (paired evidence before promoting; the v14 gain is small and from one day), 19 and 20 (cheap, strong for interviews).
- **Agree with caution:** 3 (landing probability is a real gap: training labels only exist for aircraft that landed; first step is the read-only breakdown of the 43 %, not a model), 13 (attractive and simple; backtest before believing it), 16 (track compute minutes in the ledger; cheap).
- **Would not do now:** 7 (a percentile warning replaces the capacity question with a different one; only if the AAR cannot be grounded), 8 (lifecycle events only matter once there is a schedule), 21 (after the owner has reviewed the App).
- **Zero-run work available now (read-only SQL or offline):** ideas 1, 2, 3 (the breakdown), 10, 12, 13 (backtest on stored predictions if enough exist), 15, 16, 19, 22, 23.

## Update 2027-01-01: idea 3 review done
The 9.4 % non-lander group was reviewed (`docs/NONLANDER_REVIEW_2027-01.md`): not a label gap (87 % overflights at altitude, 12 % departures and ground movements, 0 missed-landing signatures). What remains of idea 3 is a precision problem in the inbound flag; an altitude filter is a free first step and a landing-probability model a second.

## Update 2027-01-02: idea 13 strengthened, idea 6 and 5 quantified
The historical-replay C2 backtest (`docs/GATE_C_BACKTEST_2027-01.md`) found that the served Model 2 is a climatology that ignores the day's traffic, so the warning fires only at the average busy times (2 weekly slots at AAR 90), catches 7 to 10 % of over-capacity bins, and never fires at AAR 100 or more. Idea 13 (near-term demand from Model 1's predicted touchdowns, the design intent in `demand_lib`) is now the leading candidate for a warning that sees the actual day; its backtest is the next offline step.

## Update 2027-01-02 (later): idea 13 backtested
`docs/FEED_BACKTEST_2027-01.md`: a feed of Model 1's predicted landings beats the climatology only in the first 15 minutes (count error 2.34 to 2.49 against 3.15 per bin) and is structurally invalid beyond (+13 overcount in bin 1, blind after 40 minutes). As a warning driver it raises recall at AAR 90 from 0.10 to 0.35 (0.44 with a hybrid) at the price of 3 to 4 false alarms a day. Next: a proper landing probability and a stacked Model 2 v2 (offline first).

## Update 2027-01-02 (later still): stacked Model 2 v2 built and backtested
`docs/STACKED_MODEL2_PLAN.md`: a stacked forecast (climatology plus the Model 1 feed, nested leave-one-day-out) cuts count error 38 % and 20 % in the first two quarter-hours, calibrated, and dominates the climatology as a warning driver at AAR 60 and 80. It **missed the bars written beforehand** (bin 2 at 9.7 %, warning recall 0.02 at AAR 90): a mean forecast rarely exceeds the capacity. Next candidate: a warning on the forecast's upper tail (a new rule version, user decision).
