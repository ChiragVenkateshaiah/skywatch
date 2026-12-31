# Plan: let training exclude thin days (plan only, 2026-12-30)

Status: **plan only** (decisions of 2026-12-30 recorded in section 6). No code that trains or builds a training set changes with this document, nothing was run on
the workspace, nothing is promoted. Decision recorded by the user (relayed by the parent session, 2026-12-30):
*training should later be able to exclude thin days*, i.e. days failing `lib/dq.usable_day`
(< 16,500 training rows or < 95 % confirmed touchdowns). Basis: `gold_day_quality` (backlog B6, branch
`feat/gold-usable-days`), which is built but has not been run. Last measured split (2026-12-10): 44 days, 38 usable, 6 thin.

## 1. Who reads `gold_arrival_tracks` or builds a training set (by grep, 2026-12-30)

| Reader | What it does | Uses a day list today? |
|---|---|---|
| `src/train_eta.py` (retrain job task `train_eta`) | Model 1 point model, time split: all days before `test_date` train | **No.** Every day in the table, thin days included |
| `src/train_eta_weather.py` | 3-arm weather comparison, same split rule | **No** |
| `src/train_eta_transformer.py` | sequence model, train = days before `test_date` | **No** |
| `src/train_hold_risk.py` | hold-risk model on `gold_arrival_tracks` x `gold_irregularities` | **No** (reads all days; train/test by held-out segments) |
| `src/run_experiment.py` + `src/lib/experiments/` | spec-driven experiments | **Yes**: `exp.days` is fixed in the spec (`isin`), thin days were left out by hand |
| `src/run_intervals.py` | interval fit: 30 pool + 8 test days from the learning-curve spec | **Yes** (`isin(days)` from the spec) |
| `src/calibrate_interval.py`, `src/replay_coverage.py` | width calibration / coverage on days the champion never saw | **Partly**: days come from the data (`gold_touchdowns` days, by first-ingest), not from a usable list. A thin unseen day could be used |
| `src/promote_eta.py` | gate: champion vs candidate on one pinned holdout day (`test_date`, table `VERSION AS OF`) | One day, chosen by parameter. Not checked against `usable` |
| `src/monitor.py` | feature drift, reference = training population, window = all days older than the drift window | **No** (reference includes thin days) |
| `src/lib/dq.py` `day_counts_sql`, `scripts/day_quality.py` | the rule itself (read-only) | n/a |
| `src/score_eta.py`, `src/demo_refresh_prepare.py` | live scoring / demo copy of history tables | Not training; no change |
| `serving_staging/resources/skywatch.train.job.yml` | staging train on prod's `gold_arrival_tracks` (read-only) | **No**, same code path as `train_eta` |
| `src/build_gold.py` (`gold_arrival_tracks`, `gold_demand_15m`) | builds the tables | No filter; `gold_demand_15m` has its own 20-touchdown cut |

Reading: the three Model 1 trainers, hold-risk, monitor and the two coverage jobs see thin days; the spec-driven
experiments and intervals do not. **In scope (decided): `train_eta` only, plus the retrain job and `serving_staging`, which run it.** `train_eta_weather`, `train_eta_transformer`, `train_hold_risk`, the monitor drift reference and the coverage jobs are out of scope and unchanged.

## 2. Design options

- **A. Join in the training query.** Each trainer adds `.join(usable_days, "obs_date")` where `usable_days` is
  `gold_day_quality WHERE usable`. Shared helper in `lib/` so the join is written once. Pro: no table change,
  each reader opts in, easy to roll out one notebook at a time. Con: easy to forget in a new notebook; the join
  key is a string day vs `to_date(snapshot_ts)` (must match `day_counts_sql`'s `yyyy-MM-dd`, UTC).
- **B. A filtered gold view/table `gold_arrival_tracks_usable`.** Same columns, only usable days; trainers switch table name.
  Pro: one place, readers cannot forget, drift/monitor can use it too. Con: a second large object (a view is free,
  a table is a copy of 40 MB-class data); build-order dependency (view needs `gold_day_quality`, which needs
  `gold_arrival_tracks`); `VERSION AS OF` pinning for the gate works on a table, not a view over another table's version.
- **C. A flag column `day_usable` on `gold_arrival_tracks`.** Pro: trainers filter `WHERE day_usable`, nothing is deleted, A/B with and
  without thin days is one `where`. Con: **changes an existing gold table** (additive column, but every
  `SELECT *` consumer sees it, and the build gets circular: the flag needs counts computed from the table itself).

**Chosen (user, 2026-12-30): A, with the helper in `lib/`, opt-in behind a `day_filter` widget (`all` | `usable`, default `all`).** The default stays `all` until one filtered retrain has been through the promotion gate.
It changes no gold table, fits the current style (a join to `confirmed_segs` is already in every trainer), and can
be rolled out notebook by notebook, `train_eta` first. B is the fallback if the user wants readers unable to forget.
C is not recommended (circular and touches an existing table).

## 3. What it changes

- The training set shrinks by the thin days: 6 of 44 days, and about 3.5-4.7 k rows each against 18-28 k, so roughly
  **2-4 % of rows** but **14 % of days** (and the sparse-cadence era, 2025-09 to 2026-06, is where all six sit, so the
  era mix changes). The 180 s cadence days are also the ones with 54-62 % confirmed labels.
- Model results may move, up or down. The learning-curve result (L30 beat L20 by 2.3 %) was measured with the six thin days already
  excluded by hand, so the experiments are unchanged; the **retrain job** and the other trainers are the ones that change.
- **Any retrain on the filtered set goes through the existing gate (`lib/promotion.py` via `promote_eta`, same pinned
  holdout, `apply=false` in the retrain job) and is never auto-promoted.** The champion (trained with thin days) and the
  candidate are compared on the same held-out day(s); this plan does not judge the result.
- `monitor` drift reference is out of scope and unchanged (decision 2, 2026-12-30).

## 4. Failure behaviour when `gold_day_quality` is missing or stale (decided: refuse)

Decided (a): when `day_filter=usable` and the table is missing or stale, **refuse to train, say why, never silently train on all days.** (With `day_filter=all`, the default, nothing is checked and behaviour is today's.) Concretely the helper raises
a named error (and the notebook exits with `NOT READY: <reason>`, like `run_experiment`) when:
1. `gold_day_quality` does not exist;
2. it is stale: any day present in `gold_arrival_tracks` is missing from `gold_day_quality` (that also catches a table built before a backfill), or
   its `training_rows` differ from a fresh `day_counts_sql` count (cheap, one query);
3. it has no usable day, or the usable list does not contain the held-out `test_date` (the test day must itself be usable, else the comparison is meaningless);
4. the thresholds recorded in the table differ from `lib/dq.py` constants.

What counts as "stale" (item 2 above) is still open, decision 5. Rejected alternatives: fall back to all days with a warning; a default-`usable` widget with a logged opt-out.

## 5. Tests first, and the pass bar (written before any run)

Pure / local Spark tests, written before the code, in `tests/test_day_filter.py`:
1. `usable_days(day_quality)` returns exactly the days with `usable` true (boundary rows: 16,500 rows, exactly 95 %);
2. the filtered training frame on a toy `gold_arrival_tracks` has **exactly** the usable days, no row of a thin day, and every row of a usable day (row count equal to the unfiltered count minus the thin days' rows);
3. missing table, stale table (a day absent; a changed count), no usable day, test day not usable, threshold mismatch: each raises the named error, and none trains;
4. the filter never changes columns or dtypes (same schema in and out), and `day_filter=all` returns the unfiltered frame;
5. regression guard: with every day usable the output equals today's query output.

Pass bar for the **code**: all of the above green, ruff clean, existing suite unchanged, mutation check on the day
comparison and the stale check (all mutants caught or shown equivalent). Pass bar for the **model** is not set here:
a retrain on the filtered set is compared with the current champion on the *same* held-out days and judged by the
promotion gate (`lib/promotion.py` tolerances), recorded in `promotion_audit`, including a miss. A worse candidate is reported, not promoted.

## 6. Decisions for the user

### Decisions 2026-12-30 (relayed by the parent session from the user)
- **Decided 1, option:** A, join to `gold_day_quality.usable` through a shared `lib/` helper.
- **Decided 4, failure behaviour:** (a) refuse. If `gold_day_quality` is missing or stale, refuse to train and say why; never silently train on all days.
- **Decided 2 and 3, scope and default:** `train_eta` only (plus the retrain job and `serving_staging` that run it), **opt-in** behind a `day_filter` widget whose default is `all`, until one filtered retrain has been through the promotion gate. Other trainers, the monitor drift reference and the coverage jobs are not in scope.
- **Still open (nothing decided, nothing approved):**
  5. Staleness rule: day coverage + row-count recheck (proposed), or only "table exists"?
  6. Thresholds: keep 16,500 rows / 95 %, or revisit once `gold_day_quality` shows live values.
  7. Must the gate's `test_date` be a usable day (proposed yes)?
  8. Approval to run `build_gold mode=full` once (creates `gold_day_quality`) and to run one filtered retrain. Both spend quota; **not approved.**

## 7. Progress

### 2026-12-30: decisions 5 to 7 made; the filter is built and tested, NOT run, not enabled
- **Decided by the user:** (5) stale = day coverage plus counts; (6) thresholds stay 16,500 rows / 95 %; (7) the held-out `test_date` must itself be usable.
  Approved to build the filter code offline. **Not approved:** any retrain, or turning the filter on (decision 8 is still only half done: the table now exists, see
  `docs/DATA_SCALEUP_PLAN.md`; the filtered retrain is not approved).
- **Built:** `src/lib/day_filter.py` (pure checks plus a Spark join). `train_eta.py` gets a `day_filter` widget, default `all`; with `all` nothing is checked and the frame
  is returned unchanged (a test proves spark is never touched). With `usable` it refuses, by raising a named error, when: the table is missing (`MissingTableError`); its thresholds differ
  from `lib/dq.py`, higher or lower (`ThresholdMismatchError`); it is stale (`StaleTableError`: a day in gold but not in the table, a day in the table but not in gold, or any of
  training rows, touchdowns, confirmed touchdowns changed); no day is usable (`NoUsableDaysError`); the held-out day is thin or absent (`HeldOutDayNotUsableError`).
  Each model version also gets a `day_filter` tag. Variable `eta_day_filter` (default `all`) feeds the retrain job and the staging train job.
- **One deviation from section 4's wording:** a refusal is an **exception** (the job fails visibly), not `dbutils.notebook.exit("NOT READY ...")`. An exit counts as a successful task,
  so `promote_eta` would still run downstream of a training step that trained nothing. Raising fails the task and skips the gate.
- **Stricter than the section 4 text:** "stale" also covers a day the table has that gold no longer has, and changes in touchdowns and confirmed counts, not only training rows.
- **Tests:** `tests/test_day_filter.py`, 15 cases: boundary days through the real rule; the filtered frame has exactly the usable days and every row of them, same schema; each failure raises its own
  named error and trains nothing; `all` never touches spark; all days usable gives today's output; a table built before a new day arrived refuses; notebook and job wiring (opt-in, default
  `all`, no other trainer touched). Mutation checks: 16 breakages; 15 caught at once, 1 survived (a higher recorded threshold) and now has two cases. Suite 428 tests, `ruff` clean,
  `bundle validate -t dev` OK. The staging bundle fails `validate` locally with or without this change (`run_as` needs the CI service principal).
- **To use it later (needs its own go-ahead and quota):** run the retrain with `--var=eta_day_filter=usable`; `train_eta` then trains on the 38 usable days, the candidate goes through
  `promote_eta` with `apply=false`, and the gate result is recorded in `promotion_audit`, a miss included.

### 2026-12-30: the first filtered retrain ran (user-approved), gate dry run PASS
- `train_eta` with `day_filter=usable` ran on the workspace (run 261160957228537, 07:39 to 08:13 UTC): trained on the 38 usable days, test day 2026-09-01 (usable), registered
  **challenger v13** with tags `day_filter=usable`, `test_mae_min=1.063`. The filter's checks passed (table present, fresh, thresholds match, test day usable).
- `skywatch_promote_eta` dry run (`apply=false`, 08:14 UTC): **PASS**, overall MAE 1.063 vs champion v9 1.139 (+6.7 %, bar 2.0 %); `promotion_audit` row `applied=false`; `@champion` unchanged (v9).
- **What this does not show:** that excluding thin days is the cause. v13 also trained on days loaded after v9 was built, the gate uses one held-out day, and the champion was not retrained
  on the same days for comparison. A control retrain with `day_filter=all` on the same data is needed to read the effect of the filter alone. **v13 has no range width** (`eta_interval`), so promoting it
  without a calibration would remove the range from the App and briefing.
- Not applied, not promoted, filter default still `all`.

### 2026-12-30: control retrain result: the filter shows no measurable effect
- Control: `train_eta` with `day_filter=all` on the same data and test day (run 391829146943226, 10:02 to 10:35 UTC) registered **challenger v14**, `test_mae_min=1.061`, against v13 (`day_filter=usable`) at 1.063: a difference of
  0.002 min (0.2 %). Gate dry run for v14 (10:36 UTC, `apply=false`): **PASS**, 1.061 vs champion v9 1.139 (+6.9 %); `@champion` is still v9.
- Reading: the gain over v9 comes from retraining on the current, larger data, **not** from excluding the 6 thin days. One held-out day and one seed per fit: this says "no measurable effect here", not "the filter never matters".
- Consequence for this plan: keep `day_filter` opt-in with default `all`; there is no evidence to enable it by default. The filter and `gold_day_quality` stay as tested, unused-by-default tools (the table is still useful for choosing experiment days).
