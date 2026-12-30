# SkyWatch: M1 smoothing experiment (do cleaner motion features help the time-to-touchdown model?)

Status: **spec accepted by the user 2026-12-30 (D1 to D5 as drafted). Nothing is built, run or deployed.** Written before any fit, as the project requires.
Spec: `experiments/_drafts/m1_smoothing.yml` (not runnable yet, see section 6).

## 1. Question

ADS-B reports are noisy. Model 1 already uses motion features (`gs_kt`, `vrate_fpm`, `closure_kt`, `turn_rate_dps`) that are
computed from one report, or from the difference between two consecutive reports. A difference of two noisy values is
noisier still. **Does replacing them with a trailing-window average (a causal smoother) lower Model 1's error?**

Not in this experiment: crew or gate data (SkyWatch has none), a new model type, weather, more days.

## 2. What the earlier results say (so the bar is realistic)

- Model 1 (LightGBM) test MAE 1.14 min against 5.85 for distance / speed (`docs/MODEL_CARDS.md`). A Transformer challenger lost twice.
- More training days helped only at the margin (+2.30 % against a 2.0 % bar, `docs/DATA_SCALEUP_PLAN.md`).
- Weather helped +2.1 % on the production source, below its bar (`docs/WEATHER_PLAN.md`).
- So a 2 % gain is a real, hard-to-reach bar here. **A miss is a likely and acceptable result and gets written down.**

## 3. Design

**Smoother (frozen):** for each report, the plain **mean of the same segment's reports in the last W seconds, including the
current one** (`snapshot_ts` in `(t - W, t]`), ignoring null values. No value at or after `t + 1` ever enters. With no non-null
value in the window the feature is null (LightGBM handles nulls, as it does for `closure_kt` today). The window is in
**seconds, not report counts**, because history data is 60 s apart and live scoring is 15 s apart.

**Columns added to the 18 base features** (one set per window, names carry the window):

| Raw feature | Smoothed, 180 s | Smoothed, 300 s |
|---|---|---|
| `gs_kt` | `gs_sm180_kt` | `gs_sm300_kt` |
| `vrate_fpm` | `vrate_sm180_fpm` | `vrate_sm300_fpm` |
| `closure_kt` | `closure_sm180_kt` | `closure_sm300_kt` |
| `turn_rate_dps` | `turn_rate_sm180_dps` | `turn_rate_sm300_dps` |

The raw features stay (arms add columns, they do not remove any), so a smoothed feature can only help or be ignored.

**Arms:** `B` (the 18 base features), `S180` (+ the four 180 s columns), `S300` (+ the four 300 s columns).
**Data:** the same 8 held-out days and the same 30-day training pool as `m1_learning_curve.yml` (its L30 arm), source `adsbx`,
so results compare with the learning curve. Seeds 1, 2, 3. Hyper-parameters from `eta_touchdown@champion`, which were tuned on the
base features: this slightly favours `B`, and I say so rather than hide it. 3 arms x 3 seeds x 1 fold = **9 fits**
(the learning curve's 9 fits took about 2 minutes, `docs/SKYWATCH_DATA_ARTICLE.md`).

## 4. Frozen rule (fixed before any fit)

| What | Bar |
|---|---|
| **Primary: `S180` vs `B`** | mean MAE gain of at least **2 %**, and `S180` has the lower MAE on at least **6 of the 8** held-out days (same clause as the learning curve) |
| `S300` | **report only**: no pass or fail, so there is one pre-registered comparison, not two |
| Precondition 1 (before any fit) | causality tests pass: changing any later report of a segment does not change an earlier row's smoothed value |
| Precondition 2 | the smoothed features come from **one definition** used for training and for live scoring |

Reported either way: per-day MAE for all arms, and if the runner supports it MAE for the last 10 minutes before touchdown.
Not claimed from this experiment even on a pass: that live scoring improves (see section 5). A pass means "build the live
path and send a candidate to the promotion gate", never "promote".

## 5. Known risks

1. **Cadence shift.** Training days are 60 s apart; live reports are 15 s apart. A 180 s window averages about 3 points in training and
   about 12 live, so the live feature is smoother than the one the model learned. The window in seconds limits this but does not remove it.
   A pass needs a **second gate on 15 s data** before any promotion (not part of this experiment).
2. **Short histories.** A new aircraft has 1 to 2 reports, so its smoothed value equals the raw one. Training rows are built the same way,
   so train and live agree, but the gain is expected only after the first few reports.
3. **Leakage.** A centered or two-sided filter would use future reports. Only the trailing window above is allowed; it is pinned by test.
4. **Tuned on base features** (section 3): a small bias against the new arms.
5. **Sample:** 8 held-out days, one fold. The rule's 6-of-8 clause guards against one lucky day, not against every kind of luck.

## 6. Steps

| # | Step | Changes workspace? |
|---|---|---|
| 1 | Review this plan and the draft spec; decisions below | No |
| 2 | Code: register the 8 new column names in `lib/experiments/spec.py`; a Spark function `add_smoothed_features(df, window_s)` using `rangeBetween(-W + 1, 0)` over `snapshot_ts` in seconds, partitioned by `seg_id`; a pure pandas reference version; tests that the two agree and that later rows never change earlier values (mutation checks) | No |
| 3 | Move the spec to `experiments/m1_smoothing.yml`; `--dry-run` lists the 9 fits | No |
| 4 | Run `skywatch_experiment` (9 fits, one extra window query) | **Yes**: compute quota, new results table `skywatch.ml.m1_smoothing` |
| 5 | Write the result, pass or miss, in this file | No |
| 6 | Only on a pass: plan the live path and the 15 s gate | later |

## 7. Decisions needed from you

- **D1.** Windows 180 s and 300 s: accept, or change them **before** any run?
- **D2.** Plain mean (chosen for simplicity) or median? A Kalman filter is left for a later experiment, only if the mean helps.
- **D3.** Primary arm `S180`, `S300` report-only: accept?
- **D4.** Same bar as the learning curve (2 %, 6 of 8): accept?
- **D5.** Should the draft move to `experiments/` only after step 2 is reviewed (recommended)?

## 8. Decisions (2026-12-30, user)

Accepted as drafted: **D1** windows 180 s and 300 s; **D2** plain mean (Kalman only later, if the mean helps); **D3** `S180` primary, `S300`
report-only; **D4** the learning-curve bar (2 % mean MAE gain, at least 6 of 8 days); **D5** the draft moves to `experiments/` only after step 2
is reviewed. The rule in section 4 is now frozen: a change is a new, logged version of this plan, not an edit after the first fit.
Next: step 2 (code and tests, no compute). Step 4 needs compute and a go-ahead, and runs are currently refused by the workspace.
