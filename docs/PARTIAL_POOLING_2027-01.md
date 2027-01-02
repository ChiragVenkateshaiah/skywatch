# Step 0: partial pooling of Model 2's weekday profile (2027-01-02). Bars written BEFORE the run. Zero workspace runs.

## Question
The served Model 2 looks up a **weekday-specific** profile first (4 to 6 days per weekday) although its registered method is the **pooled** mean; on 38 replay days the weekday profile has error 3.17 per quarter-hour and the pooled one 2.94 (`docs/DATA_INGEST_STRATEGY_2027-01.md`). Can a **shrunk** profile (each weekday cell pulled toward the pooled value) beat the pooled one, with no new data?

## Candidates (fixed in advance; nothing else is tried)
- **P** pooled: the mean over all other days per slot.
- **W** weekday-specific with pooled fallback (what is served).
- **S(k)** shrunk: `(n * m_weekday + k * m_pooled) / (n + k)` per (weekday, slot), n = days of that weekday with a value in that slot; k in {1, 2, 4, 8, 16, 32}. **k is chosen inside each training set** by leave-one-day-out on the training days only (the test day is never used to pick k).

## Validation
Nested leave-one-day-out over the 38 usable replay days, forecasts for every slot 00:00 to 23:45 UTC, error against the actual touchdown count (a bin with no row is zero). Mean absolute error per quarter-hour.

## Bars (mine, not user-approved; they decide whether to adopt S in the next Model 2 registration and as the stacked model's baseline feature)
- **A1:** S beats P by at least **2 %** in overall MAE.
- **A2:** S is better than P on at least **20 of 38** days.
- **A3:** S is not worse than W on any weekday group (Sunday to Saturday, 7 groups) by more than 1 %.
A miss is a miss. Not claimed: that this holds on live days or other seasons; 38 days, one per month; actual counts are a lower bound on demand.
