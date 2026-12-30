# Plan: let training exclude thin days (plan only, 2026-12-30)

Status: **plan only.** No code that trains or builds a training set changes with this document, nothing was run on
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
experiments and intervals do not. Any change must say which of these it covers (decision 2).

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

**Recommendation: A, with the helper in `lib/` and the default switched to "exclude" only after the user's decision 3.**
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
- `monitor` drift reference changes if it is moved to the usable set (decision 2); keep it on the training population.

## 4. Failure behaviour when `gold_day_quality` is missing or stale (proposal, user decides)

Default proposed: **refuse to train, say why, never silently train on all days.** Concretely the helper raises
a named error (and the notebook exits with `NOT READY: <reason>`, like `run_experiment`) when:
1. `gold_day_quality` does not exist;
2. it is stale: any day present in `gold_arrival_tracks` is missing from `gold_day_quality` (that also catches a table built before a backfill), or
   its `training_rows` differ from a fresh `day_counts_sql` count (cheap, one query);
3. it has no usable day, or the usable list does not contain the held-out `test_date` (the test day must itself be usable, else the comparison is meaningless);
4. the thresholds recorded in the table differ from `lib/dq.py` constants.

Alternatives for the user: (a) the proposal; (b) fall back to all days but print a loud warning and tag the MLflow run
`day_filter=off` (this is the "silent" risk, only with a visible tag); (c) a widget `day_filter = usable | all`, default
`usable`, `all` being an explicit opt-out that is logged to the run and the audit table.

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

1. Option: A (recommended), B or C.
2. Scope: which readers filter: only `train_eta` (+ `retrain` job and `serving_staging`), or also `train_eta_weather`, `train_eta_transformer`, `train_hold_risk`, `monitor` drift reference and the two coverage jobs?
3. Default: is `usable` the default for the retrain job from the first run, or opt-in (`day_filter` widget, default `all`) until one filtered retrain has been through the gate?
4. Failure behaviour: (a) refuse (recommended), (b) warn and tag, or (c) widget with logged opt-out.
5. Staleness rule: day coverage + row-count recheck (proposed), or only "table exists"?
6. Thresholds: keep 16,500 rows / 95 % (as in `lib/dq.py`), or revisit once `gold_day_quality` shows live values.
7. Held-out day: must the gate's `test_date` be a usable day (proposed yes)?
8. Approval to run `build_gold mode=full` once so `gold_day_quality` exists (not yet run; one new table, small extra query) and to run one filtered retrain through the gate. Both spend quota and need your go-ahead.
