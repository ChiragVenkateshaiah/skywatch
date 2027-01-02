# Backtest of a warning fed by Model 1's predicted landings (2027-01-02): real signal in the first 15 minutes, no clean win yet

Read-only SQL plus local scoring with the exported v9 champion; **no job run, ledger unchanged (9 of 10)**. Scripts: `analysis/zero_run_2027_01/feed_query.sql`, `feed_backtest.py` (variants 1 to 4), `feed_backtest2.py` (adds 5 and 6). Everything is **historical replay**, labelled as such. It follows `docs/GATE_C_BACKTEST_2027-01.md` (the served Model 2 is a weekday/slot climatology that ignores the day).

## The idea tested
At each quarter-hour issue time T on the 38 usable replay days, take the inbound aircraft as of T (latest report within 60 s, at or before T; the same filters as `score_eta`), predict each one's minutes to touchdown with Model 1, count predicted touchdowns in each of the next four quarter-hours, and run the **frozen rule** (2 of the next 4 bins over capacity, one notification per warning start) against the actual counts, over the AAR sweep. 132,231 aircraft-rows at 3,548 issue times. Baseline: the climatology, leave-one-day-out.
**Variants**, defined before the first run: `feed` (every aircraft counts 1), `feed_altfilter` (drop aircraft within 25 nm at 12,000 ft or more, the cut from the non-lander review, not tuned here), `hybrid_max` (the larger of the filtered feed and the climatology per bin). **Defined after seeing the first results (exploratory, say so wherever quoted):** `feed_prob` (each aircraft weighted by its chance of landing, a leave-one-day-out rate by distance x altitude band) and `hybrid_prob` (feed_prob for the first two bins, climatology for the last two).

## Result 1, count accuracy by horizon (arrivals per quarter-hour; mean absolute error, bias; n = 3,534 per bin on 38 days)
| Forecast | bin 0 (0 to 15 min) | bin 1 (15 to 30) | bin 2 (30 to 45) | bin 3 (45 to 60) |
|---|---|---|---|---|
| climatology (leave-one-day-out) | 3.15, bias 0.0 | 3.13, 0.0 | 3.13, 0.0 | 3.13, 0.0 |
| **feed** | **2.49**, +0.7 | 14.44, **+13.3** | 10.95, **-10.9** | 11.02, **-11.0** |
| **feed, altitude filter** | **2.34**, +0.1 | 13.68, +12.4 | 10.95, -10.9 | 11.02, -11.0 |
| feed weighted by landing chance (post hoc) | 3.87, -3.7 | 5.28, -5.0 | 10.95, -10.9 | 11.02, -11.0 |
On the 3 days Model 1 never trained on: climatology 3.40 in bin 0; feed 2.74; feed with altitude filter 2.52 (n = 279 per bin): the same picture, so the in-sample advantage for Model 1 on the other 35 days does not explain it.
- **The feed beats the climatology only in the first 15 minutes** (26 % lower error with the altitude filter). Beyond that it is **structurally invalid**: Model 1 was trained on aircraft 0.5 to 40 minutes from touchdown, so it places every inbound-flagged aircraft, including overflights and aircraft that will never land (about 4 in 10 within 25 nm, more beyond), inside that window and piles them into the 15-to-30-minute bin (+13 too many), and it cannot see anything after about 40 minutes (bins 2 and 3 are empty, -11).
- **The crude landing-chance weight over-corrects** (bias -3.7 and -5.0 in bins 0 and 1): a single rate per distance and altitude cell ignores the predicted time, and near aircraft about to land are more likely to land than the cell average.

## Result 2, the warning (frozen rule; AAR sweep; n = over-capacity bins; intervals resample days)
All 38 days (Model 1 in-sample on 35 of them):
| AAR | variant | over-cap bins | notifications | precision | recall | false alarms per day |
|---|---|---|---|---|---|---|
| 90 | climatology | 239 | 23 | 0.61 | 0.10 | 0.24 |
| 90 | feed | 239 | 194 | 0.34 (0.28 to 0.40) | **0.35** (0.28 to 0.42) | 3.4 |
| 90 | feed, altitude filter | 239 | 154 | 0.33 | 0.28 | 2.7 |
| 90 | hybrid_max | 239 | 191 | 0.37 | **0.44** (0.38 to 0.51) | 3.2 |
| 90 | feed_prob (post hoc) | 239 | **0** | none | 0 | 0 |
| 90 | hybrid_prob (post hoc) | 239 | 22 | 0.59 | 0.10 | 0.24 |
| 80 | climatology / feed / hybrid_max | 423 | 67 / 277 / 289 | 0.66 / 0.47 / 0.46 | 0.22 / 0.45 / 0.46 | 0.6 / 3.9 / 4.1 |
| 60 | climatology / feed / feed alt | 1,223 | 138 / 345 / 350 | 0.76 / 0.81 / 0.83 | 0.17 / 0.43 / 0.46 | 0.9 / 1.8 / 1.6 |
| 100 | climatology / feed / hybrid_max | 74 | 0 / 87 / 75 | none / 0.14 / 0.17 | 0 / 0.16 / 0.19 | 0 / 2.0 / 1.6 |
| 110 | climatology / feed | 38 | 0 / 47 | none / 0.06 | 0 / 0.08 | 0 / 1.2 |
| 120 / 130 | climatology / feed | 10 / 6 | 0 / 10 and 6 | none / 0.10 and 0.17 | 0 / 0.10 and 0.17 | n of 10 and 6 bins: no reading |
3 unseen days, AAR 90 (25 over-capacity bins): climatology 1 notification, recall 0; feed precision 0.38, recall 0.36, 4.3 false alarms a day; AAR 100 (6 bins): feed recall 0.67, precision 0.36.

## What this says
- **There is real signal: the feed sees the actual day.** At the capacities where the climatology is nearly silent (90 to 130), the feed fires on the busy periods that really happen: recall 0.35 at AAR 90 (climatology 0.10) and 0.16 at 100 (climatology 0). The hybrid reaches 0.44 at 90.
- **But not as a clean win:** precision drops to about 0.3 to 0.4 at AAR 90 and 3 to 4 false alarms a day, and at 100 or more precision is 0.06 to 0.17. Part of what the raw feed "catches" is the **systematic overcount in bin 1** (it warns when many aircraft are simply inbound near the airport), not a calibrated prediction of landings. With the variants as built, a better recall is bought with many more false alarms.
- **The two obvious fixes do not work in their crude form**: dropping high aircraft near the airport is not enough (the overcount is mostly aircraft farther out), and a single landing-chance rate per cell undercounts.
- **What would work** (not built): count the aircraft Model 1 is actually valid for, with a proper **landing probability** that uses predicted time, distance, altitude and closure (idea 3), and learn the mapping from those counts plus the climatology to **actual arrivals per bin** (a stacked Model 2 v2, validated leave-one-day-out against the 3.15-per-bin climatology error and then through the same rule). The first-15-minute gain (26 % lower error) is the part that is already solid.

## Caveats
38 days, one per month; actual counts are a lower bound on demand; the AAR is unverified; at AAR 100 and above the over-capacity bins are few (74 to 6), so those cells are readings, not rates; v9 is in-sample on 35 of the 38 days (the three unseen days are shown separately and agree); variants 5 and 6 were defined after seeing results and are exploratory; this is not Gate C and the approved definition is unchanged; the model, the rule and the App are unchanged.
