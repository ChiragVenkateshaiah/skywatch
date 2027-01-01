# Review of near-airport aircraft with no recorded touchdown (2027-01-01): not a label gap

Read-only SQL on one replay day, **2026-12-01**; no job run; ledger unchanged (9 of 10). SQL: `analysis/zero_run_2027_01/nonlander_classification.sql`. No registrations or callsigns of individual aircraft are listed here.

## Why
The zero-run analysis (`docs/ZERO_RUN_ANALYSES_2027-01.md` section 2) found that **9.4 % of fresh aircraft within 25 nm "came within 5 nm with no touchdown recorded"** and raised a possible label gap: missed touchdown detections would bias arrival counts low (Model 2's actuals, the Gate C denominator) and leave Model 1 without outcomes for real landings. This review tests that directly.

## Method
Track segments (`seg_id`) on 2026-12-01 in `gold_tracks` that were flagged inbound at some point, came within 5 nm of KATL, and have **no row in `gold_touchdowns`** (any confidence). For each, the closest point (altitude, ground speed), the last report (distance, altitude, speed) and whether it climbs away after its closest point. Airport elevation 1,026 ft. Classes are rules, applied in this order: A = flagged grounded and within 3 nm at some point; B = track ends within 5 nm and under 1,500 ft above the airport (the signature of a landing that was not detected); C = low (under 2,500 ft above the airport) at its closest point, then climbs at least 1,500 ft (go-around, missed approach or low pass); D = at least 3,000 ft above the airport at its closest point (no approach); E = other.

## Result (2026-12-01: 434 such segments; 1,237 segments did get a touchdown row that day)
| Class | Segments | Share |
|---|---|---|
| D: passes within 5 nm at altitude (average about 33,700 ft), no approach | 378 | **87.1 %** |
| A: flagged grounded within 3 nm (departures, ground movements, small aircraft near the airport) | 54 | 12.4 % |
| C: low approach then climbs away (go-around, missed approach or low pass) | 1 | 0.2 % |
| E: other | 1 | 0.2 % |
| **B: track ends low within 5 nm (missed landing signature)** | **0** | **0 %** |
- **A is not arrivals.** In a sample of 12: airliners at zero speed on the ground at KATL that then climb and fly away to 90 to 100 nm at cruise altitude (departures, whose early reports meet the inbound rule for a moment); light aircraft passing near the airport that end far away; a few that end on the ground 15 to 100 nm away (landed elsewhere). None ends at KATL.
- A wider test found **0** non-touchdown segments that end within 10 nm and under 3,000 ft above the airport. (29 segments were slow and low at their closest point; the ones sampled are the departures above, on the ground at zero speed.)

## Conclusion
- **The 9.4 % is not a label gap.** It was counted per aircraft and time, and most of it is overflights at altitude (consistent with the earlier finding that aircraft at 12,000 ft or above within 25 nm land only 5.5 % of the time). On this day **no missed-landing signature exists**, and the touchdown table's 1,237 segments look complete for the aircraft that actually landed.
- **My earlier warning ("arrival counts may be biased low") is withdrawn for this day.** Model 2's actuals and the Gate C denominator are not shown to be undercounted.
- **What it does show:** "inbound" as flagged includes a large share of aircraft that will never approach (overflights) and a few departures. That is a precision problem in the inbound flag and in the "Inbound now" count, not a missing-label problem. It supports the cheap altitude filter (drop aircraft at 12,000 ft or above within 25 nm) and a landing-probability model for the rest, whose hard group is low aircraft near the airport (about half land).

## Caveats
- **One day** (a winter Tuesday). The rule classes are heuristics; there is no ground truth (no official arrival counts) to check the touchdown table's recall or precision. 1,237 touchdown segments in a day is plausible for a hub but is not verified against a published figure.
- Touchdown **false positives** (rows that are not landings, such as a departure's ground segment) were not tested here.
- A go-around that later lands has a touchdown row and is not in this population.
