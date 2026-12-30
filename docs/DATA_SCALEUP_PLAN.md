# SkyWatch — Data scale-up (before Arc 2)

Started 2026-12-09 (user decision: more data first, the experiment agent after; `docs/AGENT_ML_PLAN.md`).
Roadmap items: **DATA-3** (more history), then **M2-FT** and a larger-data **M1** test. This file is the
executable plan; the progress log is at the bottom. Rules are written before any download or fit.

## 1. Why

Both learned models train on a small pool: Model 1 on about 24 clear-weather days at the time of
its last full retrain, Model 2 on independent days where a plain climatology still wins
(`docs/MODEL_CARDS.md`). Arc 1 also showed that a result can change with the data source (exp 2 on
adsb.lol +11.7 %, exp 4 on ADS-B Exchange +2.1 %). More days from the **same source** is the clean
way to ask "is data the limit?".

This is a non-commercial demo project. The ADS-B Exchange archive licence (CC-BY-NC) allows that;
the credit line "ADS-B Exchange" stays in the README.

## 2. Checked on 2026-12-09 (before writing this plan)

| Question | Answer | Source |
|---|---|---|
| What does gold hold? | 27 monthly days, 2024-06-01 … 2026-12-01, all from `readsb-hist`; nothing before 2024-05 | `SELECT … FROM skywatch.stream.gold_arrival_tracks` |
| Why nothing earlier? | The first backfill used `--months 15` (newest first); older months were never requested. No note says they were rejected | README, `scripts/backfill_local.py` |
| Does the archive have them? | HTTP 200 for the first file of 2023-01-01, 2023-06-01, 2024-03-01 (3 of 17 probed) | `curl -I` |
| Cost per day at 60 s cadence | about 9 GB downloaded, about 40 min, about 117 MB landed (3 days: 28 GB, 2 h, 350 MB) | `docs/ML_ROADMAP.md` §5.2 |
| Size per day after the build | silver positions about 7.7 MB, gold training frame about 1.3 MB (40 `wxtest` days: 308 MB and 53 MB) | `DESCRIBE DETAIL` |
| Disk | 934 GB free locally | `df` |
| Months not yet in gold | 2023-01 … 2024-05 = **17 days** | count |
| Density of those months | **unknown** — step 0 measures it | — |

## 3. Rules (written before any download)

1. **One source per experiment.** New days are ADS-B Exchange `readsb-hist` days only. adsb.lol days stay
   in `skywatch.wxtest` and are never mixed into Model 1 training here.
2. **60 s cadence, 100 nm radius** (as before). Sparse 180 s days give about 60 % confirmed touchdowns
   and measurably hurt Model 1 (`train_eta.py` comments).
3. **A day is usable** only if its gold training rows are **≥ 16,500** (80 % of the lowest 60 s month
   so far, 20,434 on 2025-01-01) **and** at least **95 %** of its touchdowns are `confirmed`. A month that fails is
   recorded as thin and left out; it is not "rescued" with another cadence.
4. **Size rule.** Raw global snapshots are deleted after the filtered files are written. The filtered
   `backfill/` folder stays local (about 117 MB per day) as the rebuild source. The landing Volume and
   tables must stay inside the "few GB" demo budget; the plan measures it after the load (§4 step 4)
   and reports the number.
5. **The loaded history never changes the demo refresh.** The refresh keeps history and resets only
   the live picture (`docs/CAPABILITIES_ROADMAP.md` §1).
6. **No promotion in this plan.** Any model change goes through `promote_eta.py` / `promote_demand.py`
   and the gate, by a human, as before.
7. **Quota first.** One phase per session, each resumable; check the warehouse state before step 3;
   stop and write down the state when the quota ends.

## 4. Steps

| # | Step | Done when |
|---|---|---|
| 0 | **Density test, one day:** `python scripts/backfill_local.py --dates 2023-06-01 --interval 60 --radius-nm 100 --out ~/data/skywatch_backfill23` (about 9 GB, about 40 min, off-platform) → upload → silver → gold for that day only | rule 3 is evaluated for 2023-06-01 and written below. **Needs the user's go: it downloads 9 GB.** |
| 1 | If step 0 passes: the other 16 days, one command, resumable, in the background, a log file | 17 filtered day folders; raw deleted; the log has no unfinished day |
| 2 | Upload to the landing Volume (`databricks fs cp -r`) | `uploaded` list = the day list |
| 3 | Bronze incremental, then **Silver-only full refresh** (the 15-min watermark drops older days, the same lesson as the 2026-12 load), then gold | gold has the new days; per-day rows listed; thin days named |
| 4 | Measure sizes of landing, bronze, silver, gold; compare with the budget (rule 4) | one table of GB per layer in the log |
| 5 | **M1 learning curve** (runner change built 2026-12-09: `folds.kind: holdout` with a fixed `test:` list, and per-arm `train_days`; the spec is committed before the run): same 18 features, same held-out days, training pool of 27 days against all days | rule below |
| 6 | **M2:** smoke test that a Chronos-Bolt fine-tune can run at all on Free Edition serverless (small fit, record time); then the bake-off on the larger series | gate decides; HOLD is a result |
| 7 | Update the roadmap order and `docs/AGENT_ML_PLAN.md` (Arc 2 steps 5–7 start) | recorded |

### Rule for step 5 (written now)

Held-out days: a fixed set of 8 monthly days that are in **no** training pool (chosen by a fixed seed,
listed in the spec before the run). Arms: **A** = 27 training days (today's pool), **D** = all usable days.
Same 18 features, same hyper-parameters (`params_from` the champion), 3 seeds.

- **Data is a limit** if arm D beats A on mean MAE by ≥ 2 % **and** wins on ≥ 6 of the 8 days.
- Otherwise **data is not the limit** for Model 1 on this source, and the next model work should be
  features or uncertainty, not more days. That is a complete, documented result.

(The numbers 2 % and 6 of 8 mirror the existing gate (`min_improvement_pct`) and the Arc 1 rules; they
are decisions, not measurements. `scripts/agent_ml_chance.py`-style shuffling can be run on the result.)

## 5. Out of scope

- adsb.lol days in Model 1 training (source mismatch, rule 1).
- Other airports, other days of the month from a paid source.
- Live weather path, M3-LBL labels, a hosted model.

## 6. Risks

| Risk | Handling |
|---|---|
| Older months are thinner (less crowd-sourced coverage in 2023) | step 0 tests one month first; rule 3 drops thin days |
| 9 GB per day downloads break (network, rate limits) | the script is resumable and skips finished timestamps; a polite `User-Agent`; a log |
| Disk or time runs out | 934 GB free; about 11 h in total, background and resumable |
| The 15-min watermark hides old days in a normal refresh | the Silver-only full refresh from the previous load |
| Free Edition quota ends mid-load | one phase per session; every phase is resumable |
| More days of the same clear-weather type teach nothing new | that is what step 5 measures; "not the limit" is an accepted result |
| Source or licence terms change | credit line kept; non-commercial use only |

## 7. Progress log

### 2026-12-09 — Plan written; nothing downloaded
Facts in §2 checked. Step 0 waits for the user's go (9 GB download).

### 2026-12-09 — Step 0 started (user approved the downloads, "every day until we have ample data")
`scripts/backfill_local.py --dates 2023-06-01 --interval 60 --radius-nm 100 --out ~/data/skywatch_backfill23`
runs in the background (resumable). Steps 1+ still wait for the rule-3 verdict on this day. Built:
`folds.kind: holdout` and arm `train_days` for step 5.

### 2026-12-09 — Rule 3 is now code (`src/lib/dq.py`, `scripts/day_quality.py`, `tests/test_dq.py`)
- `usable_day()` is a pure function; the 16,500-row and 95 % thresholds are constants. Integer comparison, so
  exactly 95 % is usable and 94.9 % is not; a day with 16,499 rows is thin; impossible counts raise.
- Run on the 27 production monthly days (read-only, one SQL statement): **21 usable, 6 thin**. The split is
  wide: usable days have 20,434-27,557 rows and 98.6-99.8 % confirmed; thin days have 3,510-4,662 rows and
  53.9-61.7 % confirmed. The thresholds sit in an empty gap, not on an edge.
- The 6 thin days are the 180 s-cadence days (2025-09-01, 2025-11-01, 2026-01-01, 2026-03-01, 2026-05-01,
  2026-06-01). **Experiment 4 included them** in its 27 days, and so would the step 5 arm "A = today's pool".
  Open for the user: define arm A and the training pool as the 21 usable days (my suggestion, so "more days"
  means more *good* days), or keep all 27 for continuity with experiment 4.
- The lower bound in rule 3 was first written from a month total (20,606); the lowest single day is 20,434.
  80 % of it is 16,347, so 16,500 is a little stricter; the rule is kept as written.
- Not wired into `build_gold` yet (it is a Spark notebook; wiring needs a live run). Today it is a script
  you run after each gold build: `.venv/bin/python scripts/day_quality.py`.
- **Decision (user, 2026-12-10): arm A and the base pool = all 27 existing days**, for continuity with
  experiment 4. The 6 thin days stay in arm A. The new days added to the pool must still pass rule 3, so
  arm D adds only usable days. Report A's result with and without the 6 thin days if the gap is close.
- **Step 0 result (2026-12-10): rule 3 PASSED for 2023-06-01.** 24,688 training rows (min 16,500) and 99.5 %
  confirmed touchdowns (min 95 %). So the ADS-B Exchange 2023 archive is as dense as the 2024-2026 days.
  Download 1,440 files, 108 MB, 35.1 min, 0 missing. Upload verified 1,440 in the Volume (60 per hour).
  Load: Bronze incremental (about 1 min), Silver-only full refresh (about 30 s), gold job (about 2 min).
  `day_quality.py` now reports 28 days: 22 usable, 6 thin.
- **Decision (user, 2026-12-10): no further downloads after the 16-day batch.** The archive has only the 1st of
  each month, so 2023-01 .. 2026-12 is then complete except 4 months with no folder in the Volume
  (2025-10, 2025-12, 2026-02, 2026-04; the reason is not checked). Order: finish the 16 days, upload, load,
  run the step 5 learning curve (A = 27 existing days, D = all usable days). Only if data is a limit
  (D beats A by >= 2 % and wins >= 6 of 8) check the 4 missing months or another source.
- **Steps 1-4 result (2026-12-10).** 16 days downloaded (23,040 files, 389.8 min, 0 missing, 0 errors; 1.65 GB
  local for 17 days), uploaded (about 41 min), verified 1,440 files per day in the Volume (17 days, 0 short),
  then Bronze incremental, Silver-only full refresh, gold: all succeeded (about 4 min of pipeline/job time).
  `day_quality.py`: **44 days, 38 usable, 6 thin.** All 16 new days are usable: 18,699 to 27,759 rows
  (lowest 2023-01-01), 98.9 % to 99.7 % confirmed.
  Table sizes (DESCRIBE DETAIL): bronze 332.9 MB, silver 499.0 MB, gold 51.0 MB, about 0.88 GB in total.
  The landing Volume was not measured (a recursive listing is slow); it is the largest layer and is
  estimated at a few GB, to be measured with a SQL `LIST` or a one-off script.
- **Design problem found before step 5.** If the 8 held-out days must be outside arm A's 27 existing days,
  they come from the 17 new 2023-24 days. Then (a) arm D is only 27 + 9 = 36 days (1.33x, not 1.6x), and
  (b) D contains 2023-24 days and the test days are 2023-24 days, so D could win because of era match,
  not because of more data. The spec must fix this before it is committed.
- **Decision (user, 2026-12-11): nested learning curve replaces the two-arm A/D design.** Spec
  `experiments/m1_learning_curve.yml`, written before any fit by `scripts/make_learning_curve_spec.py`
  (seed 42). Held-out days (2 per year, from the 38 usable): 2023-06-01, 2023-08-01, 2024-06-01,
  2024-08-01, 2025-02-01, 2025-06-01, 2026-10-01, 2026-11-01. Pool: the other 30 usable days. Arms L10,
  L20, L30 are nested and keep the year mix (L30: 10/10/6/4 for 2023/24/25/26). Same 18 features, champion
  params, 3 seeds. Rule: L30 beats L20 by >= 2 % mean MAE and wins on >= 6 of 8 held-out days, else data
  is not the limit. The 6 thin days are in no arm. L10 vs L20 is reported, not judged.
- **Step 5 result (2026-12-11): the pre-registered rule says CONFIRMED, by the smallest margin.** Run
  `m1_learning_curve` (spec hash ad3b2a7d5c9c14f7), 9 fits, 2 min 18 s, results in
  `skywatch.ml.m1_learning_curve`. Mean MAE over the 8 held-out days (minutes): L10 1.3634, L20 1.3714,
  L30 1.3413. L30 vs L20: mean gain +2.30 % (need 2.0 %), won 6/8 (need 6). Per day: 2023-06-01 +4.2 %,
  2023-08-01 +1.0 %, 2024-06-01 +0.5 %, 2024-08-01 +9.3 %, 2025-02-01 +3.8 %, 2025-06-01 0.0 %,
  2026-10-01 -2.7 %, 2026-11-01 +2.3 %. All 3 seeds agree (L30 1.339-1.344, L20 1.369-1.373).
  Read with care:
  - The curve is not smooth: L20 is not better than L10 (-0.17 %, won 5/8). The gain appears only at L30.
  - One day carries it: without 2024-08-01 the mean gain of the other 7 days is about +1.3 %, under the 2 % bar.
  - 6 wins of 8 by luck alone has probability 37/256 = 14.5 % (sign test). The rule is a pass, not strong proof.
  - Held-out error is worst on the newest days (2026-10, 2026-11: 1.5 to 1.9 min), which suggests a
    time drift, not only a data-volume effect.
  Conclusion: more days of the same kind help Model 1 a little at best. It does not justify more downloads
  or a 4-month hunt now. Next model work is uncertainty ranges and features (see roadmap order).

### 2026-12-29 — Backlog B6: the gold build records the usable-day rule (`gold_day_quality`), NOT run
- **Built (offline only).** `lib/dq.py` gains `day_quality_table()` (pure, pandas) and `day_quality_dataframe()`
  (one `day_counts_sql` query, the rule in Python, back to Spark with an explicit schema).
  `src/build_gold.py` writes `gold_day_quality` in `mode=full` with `CREATE OR REPLACE TABLE`, like the other
  full-mode tables; `serving` mode skips it (it needs `gold_arrival_tracks`). One row per touchdown day with
  at least 20 touchdowns (the same cut as `gold_demand_15m`): `day`, `training_rows`, `touchdowns`,
  `confirmed_touchdowns`, `confirmed_share`, `usable`, `reasons` (null when usable), and the thresholds applied.
  The thresholds are imported from `lib/dq.py`, not copied; the comparisons stay the integer ones in `usable_day()`.
- **Additive.** No existing gold table or column changed, nothing reads the new table, and no model's
  training set changed. `resources/skywatch.gold.job.yml` is unchanged (same notebook, same parameters).
- **Tests.** `tests/test_dq.py` 17 -> 31 test cases (409 in the suite, ruff clean): boundaries (16,500 / 16,499 rows,
  exactly 95 % / one under, both at once, 19/20 and 18/20), reasons, no touchdowns, impossible counts, empty
  input, 2 local Spark tests of the SQL and the output schema (global temp views), and a wiring check of the notebook.
  Mutation check, 22 breakages of `lib/dq.py` (each comparison and threshold, both SQL filters, the table
  helper): 21 caught. One survived, "float compare" (`share < min_share` in place of the integer test); it is
  equivalent at 95 % (no touchdown count up to 3,000 differs), so it is left. A truncating `int()` instead of
  `round()` survived at first and now has a test (`min_share=0.57`).
- **Not run.** No deploy, job run, SQL or App on the workspace. `databricks bundle validate -t dev`: OK.
  The notebook cell itself (Delta `CREATE OR REPLACE`) has only been read, not executed.
- **A first `mode=full` run would change:** one new small table, `skywatch.stream.gold_day_quality` (about 45 rows),
  plus one extra small query (count over `gold_arrival_tracks`). Nothing else. Expected content, from the
  2026-12-10 measurement: 44 days, 38 usable, 6 thin.
- **Open question for the user.** Should training exclude thin days (join to `usable`)? Today the 6 thin
  days are left out of the experiment arms by hand, but `gold_arrival_tracks` and any model that reads it
  without a day list still include them. Not implemented; changing it would alter what models train on.

### 2026-12-30: `gold_day_quality` created by a small one-off, without the full gold rebuild
- **Why a one-off:** `build_gold.py mode=full` also rebuilds every gold table from all of history, including the model training tables (`CREATE OR REPLACE`),
  so it is not "one new small table". The user chose the small one-off instead.
- **Built:** `src/gold_day_quality_once.py` + job `skywatch_gold_day_quality` (on demand, `write=false` by default). It calls the tested
  `lib.dq.day_quality_dataframe` on the existing `gold_arrival_tracks` and `gold_touchdowns` and, with `write=true`, does `CREATE OR REPLACE TABLE
  skywatch.stream.gold_day_quality` and nothing else (same table properties as the gold build). 4 tests, 7 deliberate breakages all caught.
- **Ran:** print-only 07:19 UTC, then `write=true` 07:20 UTC, both `SUCCESS`. **Read back from the table:** 44 days (2023-01-01 to 2026-12-01), **38 usable, 6 thin**,
  the same split as the 2026-12-10 measurement. Thin days (all below 16,500 rows and about 54 to 62 % confirmed): 2025-09-01, 2025-11-01, 2026-01-01,
  2026-03-01, 2026-05-01, 2026-06-01.
- **Changed in the workspace:** one new table `skywatch.stream.gold_day_quality`; one new job; the bundle was deployed from this branch (workspace files now match it).
  **No other gold table, model, alias or job was touched**, and nothing reads the new table yet.
- **Still open (docs/THIN_DAY_EXCLUSION_PLAN.md):** the filter itself (decided: opt-in `day_filter`, default `all`, refuse on missing or stale) is not built; the
  staleness rule, thresholds, held-out-day rule and approval of one filtered retrain are undecided.
