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
| 2 | **(done 2026-12-30, not run)** Code: register the 8 new column names in `lib/experiments/spec.py`; a Spark function `add_smoothed_features(df, window_s)` using `rangeBetween(-W + 1, 0)` over `snapshot_ts` in seconds, partitioned by `seg_id`; a pure pandas reference version; tests that the two agree and that later rows never change earlier values (mutation checks) | No |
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

## 9. Progress

### Step 2 (2026-12-30): code and tests, built here; nothing run on the workspace
- `src/lib/smoothing.py`: the frozen definition twice. `smooth_reference` (pandas, slow and obvious, tests only) and
  `add_smoothed_features` (Spark: `rangeBetween(-(W-1), 0)` over `unix_timestamp(snapshot_ts)`, partitioned by `seg_id`, inputs cast to double).
  The 8 column names are registered in `lib/experiments/spec.py`; `Experiment.smoothing_windows()` / `needs_smoothing()` say what a spec asks for.
- **Runner wiring (`src/run_experiment.py`):** smoothing runs on the **whole confirmed segment, before the filters** (target 0.5 to 40 min,
  speed above 60 kt, non-null distance and altitude). A filter first would cut the history a later row sees; live scoring has no such cut.
  Specs that add no smoothed column skip the loop (pinned by a test on every existing spec).
- **Tests:** 23 new in `tests/test_smoothing.py` (Spark equals the reference, open lower edge, ties, unsorted input, nulls, decimals, causality
  by changing and by deleting later reports, segment independence, 15 s and 60 s cadence, runner order). The draft-spec test now asserts the draft
  **loads** and still sits in `_drafts/` (D5). Full suite 419 passed, `ruff` clean.
- **Mutation checks:** 13 breakages (each window edge, partition, null handling, mean denominator, raw column, window guard, spec registration,
  runner loop, runner select): 12 caught at once, 1 survived (dropping the smoothed columns from the runner's `select`) and now has a test.
- **Assumption not yet checked:** `snapshot_ts` is on whole seconds (15 s or 60 s pollers). The Spark version truncates sub-second parts. Check
  with one read-only query before step 4.
- **NOT done:** the spec stays in `experiments/_drafts/` until the user reviews this code (D5). No experiment ran. Scoring (`score_eta.py`) does not
  compute smoothed features yet: precondition 2 (one definition for training and live) is met by sharing `lib/smoothing.py`, but the live path is step 6.
- **Step 4 would change:** one new results table `skywatch.ml.m1_smoothing`, one extra window query, compute quota (9 fits).

### 2026-12-30: spec moved to `experiments/m1_smoothing.yml`, fits listed, NOT run (user: "dry-run only")
- Decision D5 changed by the user from "move only after code review" to "move now, no compute". The spec file is now where the runner reads it.
- `spec.load` accepts it: 38 days, 8 held out, arms B, S180, S300, windows {180, 300} s, **9 fits** (fold 0 x 3 arms x 3 seeds). Spec hash
  `06f1b2844685f741`: from now on the file is frozen; any edit changes the hash and is a new version of this plan, not an edit.
- **Nothing ran:** no job, no results table (`skywatch.ml.m1_smoothing` does not exist), no compute. To run it later:
  `databricks bundle run skywatch_experiment -t dev --var=experiment=m1_smoothing` (uses compute quota; needs its own go-ahead).
- Still unchecked: that `snapshot_ts` is on whole seconds (one read-only query before the run).

### 2026-12-31: pre-run checks (offline and read-only), run NOT started
- **Spec:** `experiments/m1_smoothing.yml` loads; hash is still `06f1b2844685f741` (frozen, unchanged); arms B, S180, S300; 8 held-out days; seeds 1 to 3; windows {180, 300} s; results table `skywatch.ml.m1_smoothing`; **9 fits**.
- **The open question "is `snapshot_ts` on whole seconds?" is answered: no.** Snapshots carry sub-second parts (for example `23:58:59.001`, `23:59:59.532`). `lib/smoothing.py` truncates to whole seconds on purpose (documented, tested), so the effect is a window edge that can move by under one second on 60-second data. Not a blocker; stated here so it is not a surprise.
- **How it runs:** the experiment job takes the spec name as a parameter **baked in at deploy time**, so a run needs `bundle deploy --var="experiment=m1_smoothing"` first. Checked with `bundle plan` from a throwaway merge (`deploy/app-redesign` + this branch; 584 tests pass, `ruff` clean): **1 job changed (`skywatch_experiment`), 0 added, 0 deleted, 30 unchanged**. A later deploy without the variable resets the job to its default spec.
- **Cost class:** one ledger run (#7 of 10) for the whole experiment; 9 fits (the learning curve's 9 fits took about 2 minutes) plus one extra window query over 38 days, so likely well under an hour (the job's timeout is 2 hours); new table `skywatch.ml.m1_smoothing` and rows in `ml.experiment_runs`. It changes no model, alias or prediction table.
- **Rule (frozen):** S180 is better than B only if it beats B by at least 2 % mean MAE and wins on at least 6 of 8 held-out days; S300 is report-only. A miss is reported as a miss.

### 2026-12-31: RESULT: **NOT CONFIRMED** (frozen rule missed; smoothing adds nothing measurable)
- **Run:** `skywatch_experiment` with `m1_smoothing`, run 491863850449807, `SUCCESS` in 2.5 min (ledger #7). 72 rows in `skywatch.ml.m1_smoothing` (8 days x 3 arms x 3 seeds), one spec hash `06f1b2844685f741` (the frozen one), 21,488 to 25,654 test rows per day. No model, alias or prediction table was touched.
- **Frozen rule (S180 beats B by at least 2 % mean MAE and wins on at least 6 of 8 days):** S180 won **4 of 8** days, mean gain **+0.1 %**. **Missed on both clauses.** S300 (report-only): won 6 of 8, mean gain +0.12 %: also negligible.

| Held-out day | n | B MAE | S180 | S300 | S180 vs B | S300 vs B |
|---|---|---|---|---|---|---|
| 2023-06-01 | 24,688 | 1.2439 | 1.2383 | 1.2423 | +0.45 % | +0.13 % |
| 2023-08-01 | 25,654 | 1.2173 | 1.2093 | 1.2095 | +0.66 % | +0.64 % |
| 2024-06-01 | 25,591 | 1.2419 | 1.2431 | 1.2392 | -0.10 % | +0.21 % |
| 2024-08-01 | 25,017 | 1.0318 | 1.0338 | 1.0308 | -0.20 % | +0.10 % |
| 2025-02-01 | 23,118 | 1.5392 | 1.5467 | 1.5382 | -0.49 % | +0.06 % |
| 2025-06-01 | 24,516 | 1.0588 | 1.0559 | 1.0574 | +0.28 % | +0.13 % |
| 2026-10-01 | 25,050 | 1.5721 | 1.5638 | 1.5724 | +0.53 % | -0.02 % |
| 2026-11-01 | 21,488 | 1.8237 | 1.8277 | 1.8290 | -0.22 % | -0.29 % |
| **mean of days** | | **1.3411** | **1.3398** | **1.3399** | **+0.09 %** (of means) | **+0.12 %** |

  (Each cell is the mean of 3 seeds.) The largest gain on one day is 0.01 minute (0.6 s).
- **Noise:** the standard deviation across the 3 seeds is about **0.005 min per day** for every arm (largest 0.015), the same size as the daily differences between arms. The day-by-day wins and losses cannot be told from seed noise.
- **What this means (and does not):** with these four smoothed features, windows of 3 and 5 minutes, and this training pool, smoothing **does not improve Model 1 measurably**. Likely reason (not tested): the model already has the speed, climb rate and distance trend it needs from the raw features and the distance-to-airport signal. Not shown: that no smoothing could help (other windows, other features, the live 15-second data, last-10-minutes MAE, which the plan listed as optional and was not run).
- **Consequence for the plan:** do not add smoothing to the production feature set. Recorded as a miss, not a pass. The idea of tuning the data further should look elsewhere (for example the freshness fix, which removes ghosts, and more recent training data, which is where v13/v14's gain came from).
- **Housekeeping:** the job `skywatch_experiment` is still deployed with `experiment=m1_smoothing` (the next deploy without the variable resets it). The results table stays as the record.
