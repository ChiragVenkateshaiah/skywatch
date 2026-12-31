# SkyWatch — ship the M1 prediction range (step 4 of `M1_UNCERTAINTY_PLAN.md`)

Status: **decisions D1-D4 made 2026-12-14; step 1 done (pure functions). No table or job is changed yet.**
Written 2026-12-14, after PR #74 (the frozen rule shipped N: prediction ± 2.0 min, about 80 % coverage).

## 1. Goal

Show "13 min (11–15)" instead of "13 min" in the App, the briefing and the chat tools, and
warn when the range stops being right. The range is a constant half-width (arm N).

## 2. Facts found before designing (read-only queries, 2026-12-14)

1. **The 2.0 min came from a different model.** The experiment trained on a 30-day pool. The live
   model is `eta_touchdown@champion` (v9), trained by `train_eta.py` on all days but one test day.
   A half-width belongs to one model version, so it must be stored per version and checked for v9.
2. **Live coverage cannot be measured today.** `skywatch.stream.predictions` has 2 rows
   (one run, 2026-11-27). `predictions_scored` has 0 rows. Live scoring is paused for the Free
   Edition quota, and the demo refresh resets `predictions` and scores one short burst.
   A coverage check that reads only live data will say "insufficient data" for a long time.
3. **Coverage already falls on the newest days** (0.77, then 0.71 on 2026-11-01). A range from the
   past under-covers the future, so the check matters more than the display.
4. `monitor.py` already has the pattern to copy: `model_health` rows with `check_type`,
   `metric_name`, `value`, `severity`, `detail`, and "insufficient data" when n is too small.

## 3. Design

### 3.1 One small table: `skywatch.ml.eta_interval`

| column | meaning |
|---|---|
| `model_version` | the champion version this width belongs to (key) |
| `halfwidth_min` | half-width in minutes |
| `target_coverage` | 0.80 |
| `n_errors`, `calibrated_on_days` | how many errors, from which days |
| `source` | `experiment` (2.0 from PR #74) or `champion_calibration` |
| `created_at` | when the row was written |

`score_eta.py` reads the row for the champion version it loaded. **No row for that version: it writes
no range (`eta_lo` / `eta_hi` null) and says so in the log.** It never invents a width.

### 3.2 Calibrate v9 itself (new notebook `src/calibrate_interval.py`)

Same method as the experiment, applied to the live model: take the champion's absolute errors on days
**it did not train on**, and set the half-width to the ceil((n+1)·0.8)-th smallest error
(`lib.intervals.halfwidth`, already tested). Candidate days: the 16 new 2023–24 days, loaded after v9 was
registered (to be verified with the version's creation time before use). Write one row to `eta_interval`.
Caveat to state in the table: those days are older than the newest days, so the width may be too narrow
for 2026 data; §3.5 is what catches this.

If v9 saw some of those days, the notebook stops and says which. It does not guess.

### 3.3 `predictions` gets two columns

`eta_lo_min = max(0, predicted_eta_min − h)`, `eta_hi_min = predicted_eta_min + h`, plus `halfwidth_min`
(so a past row keeps the width it was shown with). Written by `score_eta.py` with `mergeSchema`, which
the notebook already uses. Old rows keep nulls. `predictions_scored` carries the three columns and gets a
`covered` flag (`abs(error_min) <= halfwidth_min`).

### 3.4 Where the range appears

- **App** (`app/data.py`, `app/dashboard.py`): the map tooltip becomes "ETA 13 min (11–15)". The arrivals
  table gets one "range" column. A caption says what it means: "about 8 in 10 landings fall inside".
- **Briefing** (`lib/briefing.py`, `brief_ops.py`): the facts dict gets the range of the next arrival.
  The briefing check ("checked against the data") must accept the two new numbers, or the LLM text
  fails and falls back to the template. The template sentence becomes
  "First is DAL123 in 13 minutes (about 11 to 15)."
- **Chat tools** (`chat_tools.sql`): the arrival functions return `eta_lo_min`, `eta_hi_min`.

### 3.5 Live coverage check in `monitor.py`

New `check_type = coverage`: share of `predictions_scored` rows for the champion in the drift window with
`covered = true`. Severity `significant` when coverage < 0.70 (the floor from the frozen rule) and
`n >= min_coverage_n` (proposal 200). Below that n: write a row with severity `insufficient_data`.
Per-day coverage is also written, so one bad day is visible.

**Honest limit (fact 2):** in the demo this will mostly say "insufficient data". That is correct, and it
is shown as such, not as "OK". See decision D3 for a check that has data.

## 4. Tests (before any run)

- `halfwidth` stays as is. New pure functions in `lib/intervals.py` or a new `lib/range_ship.py`:
  `apply_range(pred, h)` (clip at 0), `coverage_row(...)` (severity from n and the floor).
- Offline unit tests: clip at 0, no row for the version gives null range, n just below and above the
  minimum, coverage exactly 0.70 (integer compare, like `usable_day`), briefing check accepts the new
  numbers and still rejects an invented one.
- Mutation checks on each new function, as in the last two PRs.
- `ruff check src app tests serving_staging` clean; `databricks bundle validate`.

## 5. Order of work (one small PR each, review between)

1. Pure functions and tests (no Databricks change).
2. `calibrate_interval.py`, run once, row for v9 written and reviewed by you.
3. `score_eta.py` writes the range, `predictions_scored` gets `covered`. One scoring run.
4. App, briefing, chat tools show the range.
5. Coverage check in `monitor.py`.

## 6. Decisions needed from you

- **D1. Width for v9:** (a) calibrate v9 on days it did not train on (recommended), or (b) use 2.0 from the
  experiment as is, tagged `source=experiment`.
- **D2. Wording in the App:** "13 min (11–15)" with a caption (recommended), or a shaded bar on the map.
- **D3. A check that has data:** (a) live check only, mostly "insufficient data" in the demo,
  or (b) also a **replay check**: score the champion on the newest complete day(s) it did not train on and
  compute coverage the same way. It works without live traffic. It costs one more small job.
- **D4. Alert threshold:** 0.70 coverage floor and n ≥ 200 (proposal), or other values.

## 7. Not in this plan

No change to the champion point model, to promotion, or to the SQL Alert (that stays in the monitor-fix item).
A retrain on the 30-day pool is a separate gated decision: the learning curve passed only at the margin.

## 8. Decisions (2026-12-14, user)

- **D1:** calibrate v9 itself on days it did not train on (stop and report if it saw them).
- **D2:** text with a caption: "13 min (11-15)", about 8 in 10 landings fall inside.
- **D3:** live check and a replay check.
- **D4:** significant when coverage < 70 % with n >= 200; fewer rows is `insufficient_data`.

## 9. Progress

### Step 1 (2026-12-14): pure functions and tests, no Databricks change
`src/lib/range_ship.py`: `pick_halfwidth` (exact version only, never a neighbour; two rows or a bad width is an
error), `range_for` (no width gives no range; lo clipped at 0), `covered_flags` (boundary counts as inside; a row
shown without a range is never covered), `coverage_row` (integer compare against the floor; below `min_rows` it
says `insufficient_data`), `unseen_days` / `check_unseen`. 10 tests in `tests/test_range_ship.py`.
Mutation checks: 7 deliberate breakages; 6 were caught at once. One survived (rounding the coverage value to one
decimal); a test for the exact value was added and now catches it.
Known: the full suite has 1 failure and 22 errors from pyspark in this environment (`test_geometry`,
`test_eta_features`); they fail the same way without these files.
Next: step 2, `calibrate_interval.py`. Open question for it: how to know which days v9 trained on. `train_eta.py`
logs only the test day, not the training days, so the notebook must derive them (version creation time against
when each day was loaded) and stop if that is not clear.

### Step 2, read-only check (2026-12-14): which days has champion v9 not seen?
Champion `eta_touchdown@champion` is v9: registered 2026-09-18 00:17 UTC (run start 00:16), held-out day
2026-09-01, registered test MAE 1.139 min. `train_eta.py` does not log the training days, but
`bronze_aircraft._ingest_ts` says when each day entered the pipeline (read-only query, 44 first-of-month days):
- **Before v9 (seen, 24 days):** 2024-06-01 to 2026-09-01, all ingested 2026-09-07. 2026-09-01 was held out.
- **After v9 (unseen, 20 days):** 17 days 2023-01-01 to 2024-05-01 (ingested 2026-12-10) and 2026-10-01, 2026-11-01,
  2026-12-01 (ingested 2026-12-06). All 20 are dense days (98.6 % to 99.7 % confirmed); the 6 thin days are all
  among the seen ones.
- Limit of the evidence: `_ingest_ts` is the bronze load time. It is trustworthy here (the bronze history shows
  no full rebuild after 2026-09-14), but `check_unseen` still runs inside the notebook as the last guard.
Consequence: calibrating on the 20 unseen days is allowed. They span two eras (2023-24 and 2026), and coverage
is known to fall on the newest days, so which days calibrate and which days check the range is a decision (D5).

**D5 (2026-12-14, user): option A.** The 17 older unseen days (2023-01-01 to 2024-05-01) calibrate the width; the
3 newest unseen days (2026-10-01, 2026-11-01, 2026-12-01) only check it. If the check fails, switch to option C and say so.

### Step 2 code (2026-12-14): built and tested, not run on Databricks yet
`src/lib/range_ship.py` gained `seen_split` (ingest time against the version's creation time; equal time counts as
seen), `split_unseen` (newest N check, older calibrate) and `calibrate` (half-width from the model's own errors on the
calibration days, coverage per check day). `src/calibrate_interval.py` and job `skywatch_calibrate_interval`
(`bundle validate` OK). The notebook only prints unless `write=true`; it refuses to write a second row for a version.
Tests: 15 in `tests/test_range_ship.py`. Mutation checks on the new code: 10 breakages, 9 caught; the survivor swaps
`make_range` for `pred +/- half`, an equivalent change here (the clip at 0 cannot change coverage, since the true
time is never below 0.5 min).
Next: deploy, run with `write=false`, review the half-width and the check coverage, then run with `write=true`.

### Step 2 result (2026-12-14): print-only run, nothing written
Job run `21688745894784` (about 1 min 15 s, serverless): `write=false`, v9, 17 unseen days calibrate, 3 newest check, no thin day.
- **Half-width 2.277 min** from 409,972 out-of-sample errors on 2023-01-01 to 2024-05-01 (v9's MAE there 1.556 min; its registered MAE is 1.139 on one 2026 day).
- **Check coverage 77.7 %** on 72,742 rows of the 3 newest days (target 80 %, floor 70 %): 2026-10-01 0.779, 2026-11-01 0.705, 2026-12-01 0.833.
  `coverage_row` says severity `none`. All three days sit inside the 0.70-0.90 band of the frozen experiment rule; 2026-11-01 is close to the floor.
- Reading: option A passes. The width is wider than the experiment's 2.0 (that came from a different model). The
  older-era width holds on the newest era, with little margin on 2026-11-01. Rows are snapshots, so the rows of one
  flight are not independent; the same counting was used in the experiment, so the numbers compare.
Next: user decides whether to write the row (`--params write=true`).

### Step 2 done (2026-12-14): the width for v9 is stored
Job run with `write=true` (about 1 min 20 s). `skywatch.ml.eta_interval` has exactly one row: v9, half-width
2.276538 min, target 0.80, 409,972 errors, check days 2026-10-01 / 11-01 / 12-01, check coverage 0.7766, source
`champion_calibration`, created 2026-12-14 13:40 UTC (read back with a query). The notebook refuses a second row
for v9. Next: step 3, `score_eta.py` writes `eta_lo_min`, `eta_hi_min`, `halfwidth_min`; `predictions_scored` gets `covered`.

### Step 3 code (2026-12-15): built and tested, not deployed or run yet
`src/score_eta.py` reads the width stored for exactly the loaded champion version from `<catalog>.ml.eta_interval`
(`pick_halfwidth`; no table or no row gives no range) and writes `eta_lo_min`, `eta_hi_min`, `halfwidth_min` to
`predictions` (`mergeSchema`; old rows stay NULL). `predictions_scored` carries the three columns and `covered`
(`range_ship.covered_sql`: |error| <= the width that was shown; NULL when none was shown).
Found on the warehouse with literal rows: Spark counts a NaN width as covered (NaN is larger than every number).
The notebook turns pandas NaN into NULL before the write, and `covered_sql` also maps NaN to NULL, so both guard it.
Tests: 17 in `tests/test_range_ship.py`, including a source-text test that pins the wiring of `score_eta.py`
(4 breakages of the notebook caught). Staging uses the same notebook; its catalog has no `eta_interval`, so it writes no range.
Next: review the diff, deploy, one scoring run (`skywatch_score_eta`), read back a row.

### Step 3 done (2026-12-15): deployed and run once
`bundle deploy` (3 files, no resource change) and one `skywatch_score_eta` run (about 1 min 25 s, run `663147849784147`).
Read back with queries:
- Latest scoring (2026-12-15 08:32 UTC): 66 inbound aircraft (data as of 2026-12-01 23:58, the last data there is), all 66 with a range,
  half-width 2.2765 for every row, range symmetric around the prediction, no negative `eta_lo_min`; 3 rows have `eta_lo_min` = 0
  (clipped: predicted ETA under 2.28 min). `predictions` now has 68 rows (the 2 old rows have no range).
- `predictions_scored`: 4 rows matched, all with a `covered` flag, 3 covered. Errors +1.21, +2.89, +1.85, +1.95 min (all
  late predictions). Four rows say nothing about coverage; they only show the columns work. The monitor needs n >= 200.
Display note for step 4: for an ETA below the half-width the range starts at 0, so it reads "0-4 min"; the App should
show it as such (no "-1" and no hidden clip).
Next: step 4, show the range in the App, the briefing and the chat tools.

### Step 4, part A (2026-12-15): App map and briefing, built and tested, not deployed
- `src/lib/range_text.py` (new; App copy in `app/lib/` via `scripts/sync_app_lib.py`): `eta_text(eta, lo, hi)` gives
  "13 min (11–16)" (half-up rounding, whole minutes, a clipped low end shows as 0); no usable range gives the plain ETA.
- App: `latest_predictions()` selects `eta_lo_min`, `eta_hi_min`, `halfwidth_min`; a table without them (staging) falls back
  to plain ETAs, and any other failure is raised, not retried. The map tooltip uses `eta_text`; a caption says
  "About 8 in 10 landings fall inside it (measured on days the model had not seen)", shown only when a range exists.
- Briefing: each "next" aircraft carries `eta_lo_min` / `eta_hi_min` (whole minutes, rounded once in the facts so the
  grounding check compares exactly). The template says "(about 11 to 16)"; the prompt tells the LLM to use those two
  numbers, never call the range certain, never state a percentage. `brief_ops.py` reads the two columns.
- Tests: 5 (`range_text`), 8 more in `test_briefing.py`, 4 in `test_app_data_range.py` (stubbed SDK). Mutation checks:
  11 breakages, all caught after two test fixes (a loose prompt test and the `brief_ops` column list were not pinned).
- **Part B, not done: chat tools.** `next_arrivals` and `aircraft` (`src/chat_tools.sql`) would return the range, but the chat
  is gated by a 44-question golden run (`chat-v2.2.3`: 43/44). Changing its tool output needs a new golden run, so it is a
  separate decision.
- Needs before the user sees it: deploy the bundle (App code, `brief_ops`), start the App, one briefing run; the briefing
  prompt changed, so one `scripts/eval_briefing.py` run is advised.

### Step 5, live coverage check (2026-12-27): built and tested, not deployed or run
- `lib/range_ship.coverage_health_rows(per_day, now)`: one overall `coverage` row (the one an alert reads) and one
  `coverage_<day>` row per day. Overall < 70 % with n >= 200 is `significant`; fewer rows is `insufficient_data`
  (value NaN, never "none"). A day alone is never `significant`: a low day reads `moderate`.
- `monitor.py` section 3b reads `predictions_scored.covered` (NULL rows left out) for the champion in the drift window
  and appends the rows; a table without a `covered` column is skipped with a message. Widget `min_rows_for_coverage` (200).
- Tests: 5 new in `tests/test_range_ship.py` (22 pass). Mutation checks: 3 breakages, all caught (one needed a new
  test for date order).
- Still open: D3's **replay check** (score the champion on the newest unseen days, same coverage rule) and chat tools
  (part B, gated by a new 44-question golden run). Nothing deployed.

### Step 5b, replay coverage check (2026-12-27): built and tested, not deployed or run
- `lib/range_ship.replay_per_day`: for each unseen day, counts true times inside the range the stored width gives (same
  rule and 0-clip as `calibrate`); no width or a day with no rows is an error. Its output feeds `coverage_health_rows`.
- `src/replay_coverage.py` + job `skywatch_replay_coverage` (on demand, `write=false` by default): reads the width for
  exactly the champion's version from `eta_interval`, takes the newest 3 usable unseen days (stops if the version saw
  any), and appends `check_type = coverage_replay` rows to `model_health`, details prefixed "REPLAY".
- Tests: 3 new (25 in `test_range_ship.py`); full suite 384 passed. Also fixed the stale test
  `test_existing_specs_load_with_no_arm_pools` (the learning-curve spec has per-arm pools on purpose; `m1_intervals.yml`
  has no arms). `ruff` clean.
- Next: review, deploy, `skywatch_replay_coverage` print-only, then `write=true`. Chat tools (part B) still need a golden run.

### Step 4, part B (2026-12-27): chat tools show the range — built and tested, NOT shipped (needs the golden run)
- `chat_tools.sql`: `next_arrivals` and `aircraft` return `eta_lo_min`, `eta_hi_min` (whole minutes, INT, right after
  `eta_min`; NULL when the row was scored without a range). The tool descriptions say the range is about 8 in 10, never
  certain, and that an empty range means "give only eta_min".
- `lib/chat.py` (App copy synced): one prompt rule (quote "about X to Y minutes" from the two numbers, no percentage, never
  make up an empty range). `PROMPT_VERSION = "chat-v2.3.0-draft"`: **the "-draft" suffix comes off only after the run below.**
- Golden set: 2 new items (`rng-01`, `rng-02`), 46 total.
- Tests: 7 new in `tests/test_chat.py` (range numbers pass the grounding check, an invented range is repaired or falls back,
  the prompt rule, the SQL column order). Mutation checks: 3 breakages, all caught. Full suite 389 passed.
- Gate before this ships: apply `chat_tools.sql` (`skywatch_chat_setup`), then `scripts/eval_chat.py` full run x3 on the 46
  items. Bar to write down before running: no drop below the 43/44 of `chat-v2.2.3`, and `rng-01`/`rng-02` pass in all 3 runs.
  If it misses, revert the prompt rule and the SQL; the part A App and briefing work does not depend on it.

### Step 4 part A and step 5b: deployed and run on the workspace (2026-12-30)
- **Replay check (step 5b), run:** `skywatch_replay_coverage` print-only at 05:34 UTC, then `write=true` at 05:44 UTC (both `SUCCESS`). Result for v9
  with the stored half-width 2.277 min: coverage **77.7 %** on 72,742 rows, above the 70 % floor, severity `none`. The job reports `written=True`;
  the rows (`check_type = coverage_replay`, details "REPLAY ...") were **not read back** from `model_health`. This uses the same newest unseen days as
  the calibration check, so it reproduces that number and is not independent evidence; 77.7 % is still below the 80 % target.
- **Part A deployed:** dev bundle deployed from commit `a59c5db` (part A and the coverage checks, **without** the draft chat prompt of part B, so the
  live chat is still `chat-v2.2.3`); App `skywatch-arrival-manager` started (RUNNING, deployment SUCCEEDED).
- **Briefing:** `skywatch_brief_ops` ran once (06:32 UTC, `SUCCESS`). The new `ops_briefings` row came from the LLM endpoint
  (`databricks-llama-4-maverick`), `check_passed = true`, and reads "DAL3143 about 0 to 3 minutes out ...". The data is the **2026-11-27 replay**
  (`stale = true`), not live. **Confirmed by the user** that the briefing is as expected.
- **App map tooltip:** **confirmed by the user** that it shows the range. Not reported yet (so not claimed): the caption under the map, the data-age
  label, the other tiles, and that the chat still answers without a range.
- **Not done:** `scripts/eval_briefing.py` (advised after the prompt change; it needs a CLI profile); chat part B (the golden run); the live coverage
  check has no live data to read yet.

### Step 4, part B: golden run 2026-12-30: MISS by the bar written before the run (not shipped)
Setup: tools applied (`skywatch_chat_setup`, range columns live), draft prompt `chat-v2.3.0-draft`, 46 items, `--snapshot`, 3 full runs
(local `scripts/eval_chat.py` through a token wrapper; data version 2026-12-15T08:32 UTC, the replay). **Bar (fixed before the runs):** the 44 original
items at least 43/44 in each of 3 runs, and `rng-01` and `rng-02` pass in all 3.

| Run | All items | Original 44 | `rng-01` / `rng-02` | Failing items |
|---|---|---|---|---|
| 1 | 44/46 | **42/44** | pass / pass | `live-04` (mentions), `doc-05` (grounded) |
| 2 | 44/46 | **42/44** | pass / pass | `live-04` (mentions), `doc-06` (grounded) |
| 3 | 44/46 | **42/44** | pass / pass | `live-04` (mentions), `doc-05` (grounded) |

Other metrics were steady: tool selection 46/46, refusals 5/5, grounded 43/44 each run.
**Verdict: the bar is missed** (42/44 in every run). The range items themselves worked: the answers quote "about 7 to 12 minutes" around 9.6 and
"about 0 to 3 minutes" for DAL3143, grounded, with no percentage.

**Diagnosis of the misses (traced, not changed):**
- `live-04` ("Which aircraft lands next?") fails in all 3 runs, but it is **not caused by this change**: the same item run 3 times with the old
  `chat-v2.2.3` prompt against the same data also fails 3/3. In this replay run the per-aircraft minutes are measured from different snapshot times,
  so `next_arrivals` ranks N8139H first (touchdown 23:59, 9.6 min) while DAL3143 has the smallest minutes (1.2 min, 00:00). The model answers with the
  smallest minutes (DAL3143) and the golden check expects row 0. The 2026-10-24 runs used a different dataset where both orders agree. Treat it as a
  **replay-data and golden-item defect**, not a range regression. Editing the item after seeing the result would move the goalposts: it needs its own
  decision and a golden-set version.
- `doc-05` / `doc-06` are the known flaky pair (CHAT_KNOWLEDGE_PLAN: the model skips or misquotes `search_docs` about one time in three).

**Actions taken (as the plan said to do on a miss):** the live chat tools were **reverted**: `skywatch_chat_setup` was re-run from the part-A-only
commit, and `next_arrivals` no longer returns the range columns (verified by a read-back). The App chat is still `chat-v2.2.3`. On the branch the prompt
stays `chat-v2.3.0-draft` and the SQL change stays in history; nothing is shipped.
**Open decisions for the user:** (1) accept the miss and park part B; or (2) version the golden set (fix `live-04` to accept the earliest touchdown by
time or by minutes) and re-run on fresh live data, where the two orders agree.

### Step 4, part B: second golden run set on a single-snapshot run (2026-12-30): still a MISS by the same bar, narrowly
Why a second set: set 1 was invalid for `live-04` because the scored run mixed positions 14 minutes apart (`score_eta` scores each aircraft's latest report
within `freshness_min` = 20 min of the newest position; the stale `N8139H`, 9.6 min away at 23:59, ranked first while `DAL3143` had 1.2 min).
**Change of data only:** `skywatch_score_eta` run once with `freshness_min = 1`: **64 aircraft, 0.0 min spread, all with a range**, model v9
(scored_at 2026-12-30T07:01:31Z, still the December replay). Same bar, same 46 items, same draft prompt `chat-v2.3.0-draft`, same wrapper, `--snapshot`.

| Run | All items | Original 44 | `rng-01` / `rng-02` | `live-04` | Failing items |
|---|---|---|---|---|---|
| 1 | 45/46 | 43/44 | pass / pass | pass | `doc-05` (tool choice: skipped `search_docs`) |
| 2 | 46/46 | 44/44 | pass / pass | pass | none |
| 3 | 44/46 | **42/44** | pass / pass | pass | `doc-05`, `doc-06` (tool choice) |

**Verdict by the bar fixed before the first run (originals at least 43/44 in every run, range items in all 3): MISSED, by one point in run 3.**
The range items and `live-04` pass 3 of 3 on valid data, grounded answers 44/44 in all runs, refusals and tool use otherwise steady. The only failures are the
known flaky `doc-05` / `doc-06` pair (the model skips `search_docs` about one time in three; CHAT_KNOWLEDGE_PLAN), which has nothing to do with the range.
The project's own history counts a 42/44 run as below the ship bar (the earlier candidate "not deployed", CHAT_KNOWLEDGE_PLAN 2026-10-24), so the bar is not
reinterpreted after the fact. Not claimed: that the range does no harm to the doc questions (the pair also failed 1 or 2 times in set 1 and in v2.2.x).
**Actions:** live chat tools reverted again (`skywatch_chat_setup` from the part-A-only commit; read-back shows no range columns); App chat is still `chat-v2.2.3`;
the prompt stays `chat-v2.3.0-draft`; nothing shipped. **Side effect that stays:** the 64-aircraft run is now the latest run in `predictions` (App map and
briefing use it).
**Options for the user:** (1) park part B until the `doc-05` / `doc-06` reliability is fixed as its own versioned prompt change with its own gate;
(2) run a third set as a new, separately pre-registered attempt (not to be used to overturn this miss); (3) ship the range in the chat anyway, as an
explicit exception to the bar, with this table as the evidence.

### Step 4, part B: PARKED by the user (2026-12-30)
Decision after the two golden sets: **park the range in the chat tools.** Nothing ships and no further run is planned for it now.
- **Affected:** only the chat. Its answers keep giving minutes without the range, so the chat and the map tooltip / briefing present the same flight differently.
  Roadmap item B4 stays open.
- **Not affected:** the App map tooltip and caption, the ops briefing, the stored range columns and width, the replay and live coverage checks, the Genie lane
  (it reads `predictions` directly), M3, the smoothing spec, the thin-day plan and the article (which already says the chat tools do not return the range yet).
- **State left behind:** live chat tools are the part-A-only version (no range columns, verified by read-back); the App chat is `chat-v2.2.3`; the branch keeps
  the SQL change, the prompt `chat-v2.3.0-draft` and the 46-item golden set. The 64-aircraft single-snapshot run stays as the latest run in `predictions`.
- **To retry later:** first fix the `doc-05` / `doc-06` reliability (the model skips `search_docs` about one time in three) as its own versioned prompt change with its
  own pre-registered gate; then re-run the range on fresh or single-snapshot data with a newly written bar. Do not re-run this set to overturn the miss.

### 2026-12-30: part B moved out of the range branch (so it cannot reach `main`)
The parked part B code (draft prompt `chat-v2.3.0-draft`, range columns in `src/chat_tools.sql`, the 2 extra golden items and their tests) was reverted on this branch with one
new commit (no history rewritten) and is kept on branch `parked/chat-range-part-b`, which points at the last commit that still has it. Reason: the branches for lane E and
the smoothing work were cut from this one, and a merge to `main` would have put the parked prompt where the next App deploy from `main` could ship it. This branch now
has the shipped chat prompt `chat-v2.2.3` and the 44-item golden set. To retry later: cherry-pick or merge the parked branch after the `doc-05` / `doc-06` fix has its own gate.


### 2026-12-30: range width for a retrained model, step 1 BUILT OFFLINE on `feat/range-width` (nothing run)
Spec: `docs/RANGE_WIDTH_PLAN.md` (branch `docs/next-phases-plan`) sections 3, 4, 5, 8; the design and the acceptance rule are frozen by the user.
**Built (all tests first, 385 -> 425 tests, ruff clean, `databricks bundle validate -t dev` = Validation OK):**
- `lib/range_ship.py`: `crossfit_width` (injected fit and predict; width = `halfwidth` of pooled out-of-fold absolute errors, 5 year-stratified `day_folds`, seed 42,
  errors on usable days only, every fold trains on all other days except the test day, check = the FINAL model on the test day), `accept_width` (integer comparison,
  70 % floor), `check_day_quality` (refuses an empty or stale `gold_day_quality`, or a test day that is not usable). 21 tests.
- `src/calibrate_crossfit.py` + `resources/skywatch.calibratecrossfit.job.yml` (on demand, no schedule, `write` default false): prints width, per-day and by-year coverage,
  check coverage and verdict; writes ONE `eta_interval` row (`source = crossfit_calibration`) only if `write=true` AND accepted AND the version has no row. 8 wiring tests.
- `lib/promotion.py` `require_range_for_apply` + `src/promote_eta.py` (new widget `allow_no_range`, bundle variable `eta_allow_no_range`, default "false"): `apply=true` refuses
  (`NoRangeError`, before any tag, alias or audit write) without a row with a usable width for the challenger's exact version; dry runs skip it. The retrain job stays `apply: "false"`. 9 tests.
- `train_eta.py`: comment only (the markdown said everything BEFORE the test day trains; the code trains on every day except the test day). Own commit, 3 tests; only `# MAGIC` lines changed.

**Mutation checks (about 70 breakages tried; survivors listed):** lib 27 mutations (test day in training or pool, held rows in training, thin days dropped from training or added to the errors,
fold skipped or duplicated, median / np.quantile / last-fold width, check by a fold model, fold seed ignored or changed, frozen constants changed, inclusive edges, by-year grouping, accept `>`,
rounded percent, floor ignored, quality guard variants): all killed except (a) **accept as float ratio `n_covered / n >= 0.7`: equivalent**, no (n_covered, n) up to n = 3000 differs from the integer rule;
(b) two that first survived (last-fold width on a lucky tie; accept with no rows) were fixed by more tests, then killed. Notebook and job 16: all killed (one survivor, a day filter, fixed by a narrower test slice).
Promotion guard 16: all killed (one, NaN width, fixed by adding an infinity case). train_eta text 4: all killed.

**NOT run:** nothing on the workspace (no deploy, job, SQL, warehouse or App). `calibrate_crossfit` has never executed: its Spark/MLflow code is covered only by wiring tests and review.
**What steps 2 and 3 of the plan would change in the workspace (each needs its own go-ahead and a ledger slot):**
- Step 2 (`write=false`): one job run, no change to any table (5 LightGBM fits and one scoring; prints the numbers and the verdict).
- Step 3 (`write=true`, only if accepted): one job run that appends ONE row to `skywatch.ml.eta_interval` for the challenger's version. Needs a deploy of this branch first (the new job and the promote widget).
**Open points for review:** `gold_day_quality` is not built on this branch, so `check_day_quality` assumes columns `day`, `training_rows` and `usable` (or `status = 'USABLE'`); a different schema fails closed (refusal), not open.
`calibrate_crossfit` also refuses to write when `folds` is not the frozen 5 (an exploration is print-only), and when the test day is not a usable day.

### 2026-12-30: review of the range-width build (lane R) found and fixed one defect
- **Defect found by a read-only comparison on the real tables:** the notebook's staleness check compared every day of the training frame with `gold_day_quality`, but the frame has
  **91 days** and the table **44**: the other 47 are month-end spill-over days (15 to 34 training rows, fewer than 20 touchdowns) that the table leaves out by design. As built it would have
  called the table "stale for 47 days" and refused on every run. The 44 shared days matched exactly (0 count mismatches).
- **Fix (reviewer, on this branch):** `check_day_quality` now takes a fresh recount with the table's own cut (`dq.day_counts_sql(schema, 20)`) and compares the table with that recount; the frame must match
  the recount on every counted day; spill-over days train every fold and are never usable or held out. 4 tests changed or added, mutation checks on every condition of the guard (11 breakages: 10 caught
  at once, 1 survived, a frame with more rows than the recount, and now has a test). Suite 426 tests, `ruff` clean, `bundle validate -t dev` OK.
- **Still not run:** nothing in this plan has touched the workspace. The first run (print-only) needs a go-ahead and a ledger slot.
