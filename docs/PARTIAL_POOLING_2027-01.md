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

## Result (2027-01-02; one run, exactly as planned; script `analysis/zero_run_2027_01/pooling.py`)
Nested leave-one-day-out on the 38 usable days; mean absolute error per quarter-hour (mean of the 38 day errors):
| Profile | MAE | against pooled | against served (W) |
|---|---|---|---|
| **P** pooled | **2.9387** | | 7.4 % lower |
| **W** weekday-specific (what is served) | 3.1741 | 8.0 % higher | |
| **S** shrunk, k chosen inside each training set | 2.9383 | 0.02 % lower | 7.4 % lower |
- Days: S beats P on **23 of 38**, S beats W on 28 of 38, **P beats W on 26 of 38**.
- **The shrinkage chose k = 32 (the largest value in the fixed grid, meaning almost complete pooling) in 37 of 38 folds** (k = 16 once): the data see no usable weekday structure. By weekday (4 to 6 days each) S and P differ by under 1 % everywhere; W is 5 to 13 % worse than S on every weekday.
- **Bars:** A1 (S at least 2 % better than P) **not met** (0.02 %); A2 (23 of 38, need 20) met; A3 (S within 1 % of W on every weekday) met. **Verdict: a miss: partial pooling adds nothing over the pooled profile.**
## What it means
- **No weekday profile can be justified with 4 to 6 days per weekday.** The pooled profile is the best simple mean and it is **7.4 % better than what Model 2 serves today** (from code and registry: the wrapper looks up the weekday entry first; its own backtest chose the pooled method). That is a free improvement at the next Model 2 registration (needs a registration run and the promotion gate, planned for the reset window); no new data is needed for it.
- It also says **why more days matter**: weekday structure is invisible at this size; it would need several times more days to show (the learning curve was still falling at 37).
- The stacked model's baseline feature and any Model 2 comparison should use the **pooled** profile.
- Caveats: 38 days, one per month (so months, not weekdays, are sampled evenly); the k grid stopped at 32 and the choice sat at its edge (a larger k would equal the pooled profile); replay data; nothing in the model, tables or App changed.
