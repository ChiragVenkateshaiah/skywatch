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

## Results (2027-01-02; run once, exactly as planned; nothing tuned; script `analysis/zero_run_2027_01/stacked_backtest.py`, library on branch `feat/stacked-demand`)
Nested leave-one-day-out on the 38 usable replay days, 13,884 (issue time, bin) rows per fold. **Historical replay; v9 is in-sample on 35 of the 38 days; the 3 unseen days are shown separately.**

### Count accuracy (mean absolute error, arrivals per quarter-hour; bias in brackets)
| Forecast | bin 0 (0 to 15 min) | bin 1 | bin 2 | bin 3 (45 to 60) |
|---|---|---|---|---|
| climatology (leave-one-day-out) | 3.150 (0.00) | 3.135 (0.00) | 3.129 (0.00) | 3.129 (0.00) |
| feed alone, altitude filter | 2.339 (+0.11) | 13.679 (+12.41) | 10.946 (-10.95) | 11.020 (-11.02) |
| **S1, ridge per bin** | 2.024 (0.00) | 2.809 (0.00) | 3.165 (0.00) | 3.162 (0.00) |
| **S2, LightGBM (primary)** | **1.956** (+0.15) | **2.516** (-0.05) | **2.827** (-0.04) | **2.966** (-0.07) |
- **S2 against the climatology: 37.9 %, 19.7 %, 9.7 % and 5.2 % lower error in the four bins.** It beats the climatology on **38 of 38 days in bin 0, 37 of 38 in bin 1** and 37 of 38 over all bins. The feed's +12 and -11 biases are gone (|bias| at most 0.15).
- **The 3 days Model 1 never trained on** (n = 279 rows per bin): S2 1.943, 2.576, 2.924, 3.026 against climatology 3.401, 3.420, 3.364, 3.350: **42.9 %, 24.7 %, 13.1 % and 9.7 % lower**. No sign that the in-sample advantage for Model 1 inflated the result; if anything the gain is larger on unseen days.
- S1 (linear) helps only the first two bins; S2 is better in all four.

### The warning (frozen rule; AAR sweep; n beside every cell)
38 days, over-capacity bins in brackets:
| AAR | forecast | notifications | precision | recall | false alarms per day |
|---|---|---|---|---|---|
| 80 (423) | climatology | 67 | 0.66 | 0.22 | 0.61 |
| 80 | feed alone, altitude filter | 248 | 0.49 | 0.42 | 3.32 |
| 80 | **S2** | 63 | **0.84** (0.74 to 0.93) | **0.25** (0.19 to 0.30) | **0.26** |
| 90 (239) | climatology | 23 | 0.61 | 0.10 | 0.24 |
| 90 | feed alone, altitude filter | 154 | 0.33 | 0.28 | 2.74 |
| 90 | **S2** | **4** | 0.75 (0.25 to 1.0) | **0.02** | 0.03 |
| 60 (1,223) | climatology / S2 | 138 / 225 | 0.76 / 0.84 | 0.17 / 0.28 | 0.87 / 0.95 |
| 100 to 130 | S2 | 0 | none | 0 | 0 |
- At AAR 80 and 60 the stacked forecast **dominates the climatology** (higher precision, equal or higher recall, fewer false alarms). **At AAR 90 and above it is almost silent.**
- **Why:** a mean forecast is regressed toward typical days. The S2 mean exceeds the AAR-90 capacity (22.5) in only **0.45 %** of (issue time, bin) pairs, while the actual count did in **5.7 %** (the climatology: 1.7 %); the largest S2 mean is 25.9 and the largest actual count is 36. The frozen rule warns when the **mean** of at least 2 of the next 4 bins is over capacity, which a good mean forecast rarely is. The rule, not the forecast, is the limit.

## Verdict against the bars written before the run: **NOT MET (a miss), as written**
| Bar | Result | Met |
|---|---|---|
| B1 accuracy: error at least 10 % lower on **every** bin, and lower on at least 24 of 38 days in bins 0 and 1 | 37.9, 19.7, **9.7, 5.2 %**; days won 38 and 37 | **no** (bin 2 by 0.3 points, bin 3 by 4.8) |
| B2 calibration: |bias| at most 0.5 in every bin | 0.15, 0.05, 0.04, 0.07 | **yes** |
| B3 warning at AAR 90: precision at least 0.5, recall at least 0.25, at most 1.0 false alarms a day | precision 0.75, **recall 0.02** (4 notifications), 0.03 a day | **no** |
A miss is a miss: the bars are not changed after the fact. What is true at the same time: a large, consistent accuracy gain in the first 30 minutes on every day but one, confirmed on the 3 unseen days; a bias-free forecast; and a warning that is better than the climatology at AAR 60 and 80 and silent at 90 and above.

## What this means and what it does not
- **Model 2 v2 is worth having as a forecast**: 38 % and 20 % lower error in the first two quarter-hours, calibrated, with no live data needed beyond what `score_eta` already sees. It is a replay result; no scoring notebook, registration or live test exists.
- **The warning rule is now the weak part.** To warn on overloads the forecast must speak about the **upper tail**, not the mean: for example a rule on the forecast's upper quantile or on the probability that a bin exceeds capacity, with the spread taken from the out-of-fold residuals (the Poisson spread used here is an assumption). That is a **new rule version** (`docs/M3_WARNING_PLAN.md` says rule values change only as a new logged version, and the Gate C definition forbids changing them after seeing a result): **not done, a decision for the user.** It is the natural next backtest, with bars written first.
- Caveats: 38 days (one per month); actual counts are a lower bound on demand; the AAR is unverified; bins 2 and 3 gain little because Model 1 cannot see beyond about 40 minutes; v9 in-sample on 35 days (unseen days agree); hyperparameters fixed in advance, not tuned; the served Model 2 (v3) and the App are unchanged.

## Correction (2027-01-02, later): the fair baseline is the pooled profile, and against it the gain is in the first 30 minutes only
The baseline above ("climatology", 3.15 / 3.14 / 3.13 / 3.13) is the **served-style weekday-specific** profile. With only 4 to 6 days per weekday it is noisy, and a **pooled all-weekday profile is better** on the same nested leave-one-day-out days: MAE **2.91 / 2.91 / 2.90 / 2.90** per bin (2.939 over all 96 slots at 37 training days, against 3.174 for the weekday-specific one). Against the pooled baseline the stacked S2 is **32.8 %, 13.4 %, 2.6 % lower and 2.2 % higher** in bins 0 to 3 (1.956, 2.516, 2.827, 2.966 against 2.909, 2.905, 2.901, 2.903). **So the accuracy gain is real in the first 30 minutes (33 % and 13 %) and essentially zero after that**; the 38 % and 20 % headline above is against the weaker baseline and overstates bins 1 to 3. The pre-written bars were tested against the weekday-specific baseline as planned (miss); against the pooled one B1 would fail more clearly (bins 2 and 3). The conclusion "a good forecast for the first 30 minutes, nothing beyond" is the one to quote. See `docs/DATA_INGEST_STRATEGY_2027-01.md`.
