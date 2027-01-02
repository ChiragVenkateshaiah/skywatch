# Stacked Model 2 v2: climatology plus the live Model 1 feed (plan and bars written BEFORE the first run; 2027-01-02)

**Offline only, zero workspace runs, ledger unchanged (9 of 10).** User asked to "build the stacked model" after `docs/FEED_BACKTEST_2027-01.md`. The bars below are **my proposal, written before any result, not approved by the user**; they decide whether to keep building, not whether to deploy. Any change after the first run is a new dated version of this file, and any variant added after seeing a result is labelled exploratory wherever quoted.

## Goal
A forecast of arrivals per quarter-hour for the next four bins (0 to 60 minutes) that **sees the actual day**, better than the weekday/slot climatology (leave-one-day-out mean absolute error 3.15 per bin), usable by the frozen warning rule.

## Design
- **Unit:** an issue time T (every 15 minutes on each of the 38 usable replay days) and a horizon bin b in 0..3 (bin b = [T + 15b, T + 15(b+1))). Target: the **actual touchdown count** in that bin (no row = 0).
- **Features** (all computed from data at or before T, plus the climatology):
  1. `clim`: the weekday/slot climatology mean for that bin;
  2. `feed_raw`, `feed_alt`, `feed_prob`: Model 1's predicted touchdowns in that bin, counted raw, with the 12,000 ft altitude filter (within 25 nm), and weighted by a landing chance (rates by distance band x altitude band, as in the feed backtest);
  3. the same three counts for all four bins of the issue time (12 numbers: shape of the incoming wave);
  4. `n_inbound`: number of inbound aircraft as of T; `b`: the horizon bin; `hour_sin`, `hour_cos` of T.
- **Models, fixed in advance (no tuning):** **S1** ridge regression per bin on [`clim`, `feed_raw`, `feed_alt`, `feed_prob`] of that bin (alpha 1.0); **S2** LightGBM with a Poisson objective on all features (200 trees, learning rate 0.05, 8 leaves, at least 50 rows per leaf, seed 1). **S2 is the primary**, S1 the simple reference. Spread for the rule: mean plus 1.2816 x sqrt(max(mean, 1)) as the served climatology does.
- **Validation: nested leave-one-day-out.** For each test day d the model is trained on the other 37 days. Every leakage source is excluded at both levels: the climatology and the landing-chance rates used as features of a training day d' are computed **without d and without d'**; for the test day they are computed without d. (A test pins that changing the test day's actuals changes no training feature.)
- **Model 1 is v9, in-sample on 35 of the 38 days** (its training pool), which flatters the feed features. The **3 days it never trained on** (2026-10-01, 11-01, 12-01) are reported separately; they are few, so they confirm or contradict, they do not prove.

## Bars (proposal; "better" means all of these for the primary S2, on the 38 nested-LODO days)
- **B1, accuracy:** mean absolute error at least **10 % lower than the climatology on every one of the 4 bins**, and lower on at least **24 of 38 days** for bins 0 and 1. (The feed alone already gives about 26 % in bin 0 and is invalid in bins 1 to 3; the bar asks whether stacking fixes bins 1 to 3.)
- **B2, calibration:** mean error (bias) within **+/-0.5 arrivals** per bin in every bin (the feed's +13 and -11 must be gone).
- **B3, warning at AAR 90 (the assumed capacity; 239 over-capacity bins):** **precision at least 0.5, recall at least 0.25 and at most 1.0 false alarms per day**. (Climatology: 0.61, 0.10, 0.24; feed: 0.34, 0.35, 3.4.) At AAR 100 to 130 the result is reported with n and **no bar** (74 to 6 over-capacity bins).
- **Not claimed whatever the result:** that it works live (no live data), that it is better than v3 in production (v3's exact profile was not available), anything about staffing. It would be a **replay result**.
A pass means "worth building a scoring notebook, a registration and a live test"; a miss is written as a miss with the numbers.

## Outputs
A tested library (`src/lib/stacked_demand.py`: bin counting, exclusion-aware climatology and rates, feature assembly, ridge and LightGBM fit/predict wrappers, the replay judge input), a backtest script, and a results section appended here. The served Model 2 (v3) is not touched.
