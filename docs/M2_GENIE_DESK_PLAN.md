# SkyWatch: M2, the arrivals desk (Genie space upgrade, trusted functions, benchmarks)

Status: **design and first local build, 2026-12-23. Nothing in the workspace is changed yet.**
Milestone M2 of `docs/roadmap_fde.md` (on branch `feat/m1-range-ship`). Order: G2, then G1, then G3.
M1 findings (what the space holds today) are in `docs/M1_CHECKS.md` (branch `feat/m1-checks`).

## 1. Goal

A supervisor asks Genie: *"Is the next hour going to be heavy?"* or *"Who lands in the next 20 minutes,
and how sure are we?"* Genie answers from tested SQL functions and from the prediction tables, with the
range and the age of the data in every answer.

**Design rule:** the ML models predict; Genie only queries and explains what they wrote.
SkyWatch has **no gate or crew data**. No function, instruction or answer states a crew or gate count.

## 2. Facts checked (read-only queries, 2026-12-23, warehouse `8fd481cbf45ac93e`)

1. The prediction table is `skywatch.stream.predictions`, **not** `skywatch.ml.predictions` (that name does
   not exist). It already has `eta_lo_min`, `eta_hi_min`, `halfwidth_min` (range columns from M1).
   Columns: `scored_at, model_version, icao, callsign, ac_type, apt_icao, snapshot_ts, dist_to_apt_nm,
   predicted_eta_min, predicted_touchdown_ts, phase, eta_lo_min, eta_hi_min, halfwidth_min` and model features.
2. `skywatch.ml.eta_interval` has 1 row: model 9, half-width 2.2765 min, target coverage 0.8, 409,972
   errors, `check_coverage` 0.7766 on check days 2026-10-01, 2026-11-01, 2026-12-01, source
   `champion_calibration`, created 2026-12-14.
3. `skywatch.stream.demand_forecast` (Model 2) has 12 rows: one run, scored 2026-11-27, 12 bins from 06:00,
   columns `bin_start_ts, horizon_step, arrivals_so_far, predicted_q10/q50/q90/mean`. Values are small
   (first-hour total 8.0): it is a replay, not a busy hour.
4. `skywatch.stream.predictions` has 68 rows: the latest run (2026-12-15 08:32 UTC, model 9) has 66, the
   other 2 are from 2026-11-27 and have no range. The touchdown times are on 2026-12-02: **the data is a
   replay**. In the latest run 12 aircraft are within 10 min and all 66 are within 30 min.
5. `skywatch.stream.predictions_scored` has 4 rows (3 covered). Coverage cannot be quoted (n < 200).
6. `skywatch.stream.irregularity_flags` has 0 rows. It is **not** added to the space.
7. The workspace already has `skywatch.chat.*` functions (`next_arrivals`, `demand_outlook`, ...), created
   by `src/chat_tools.sql` for the App chat. They have no range columns. The new functions use a new
   schema `skywatch.genie` so the chat is not changed. (Whether `skywatch.chat` can be listed with the
   warehouse was not checked.)
8. Each function body was run as a plain SELECT with literal values and returned rows (results in section 4).
   **Not verified:** that `CREATE FUNCTION` accepts `current_timestamp()` in the body, and that Genie
   accepts these functions as trusted assets. Both are tested at deploy step 2 and 5.
9. The AAR of 90 per hour for KATL comes from `src/chat_tools.sql`. It is **unverified**. The instructions
   tell Genie to ask for the AAR, not to assume it.

## 3. Files in this first build

| File | Content |
|---|---|
| `sql/genie/functions.sql` | G2: schema and 7 functions (blocks split by `-- ;;`) |
| `sql/genie/instructions.txt` | G1: general instructions text for the space |
| `sql/genie/sample_questions.txt` | G1: 10 sample questions |
| `sql/genie/benchmarks.json` | G3: 13 benchmarks and the pass bar (written before any run) |
| `tests/test_genie_sql.py` | 12 text tests (no Databricks calls) |

## 4. G2: trusted SQL functions (`skywatch.genie`)

All use the latest run (`max(scored_at)`) and return `scored_at` and its age in minutes, so an old replay is
visible. Look-ahead is clamped to 1 to 180 minutes.

| Function | Signature (returns table) | Reads | Run as SELECT on 2026-12-23 |
|---|---|---|---|
| `arrivals_in_next(minutes INT)` | rank, callsign, ac_type, eta_min, eta_low_min, eta_high_min, touchdown_utc, dist_nm, phase, scored_at, run_age_min | `stream.predictions` | 30 min: 66 rows; 10 min: 12 rows; age 12,123 min |
| `arrivals_count_next(minutes INT)` | look_ahead_min, expected_arrivals, surely_within, possibly_within, model_version, scored_at, run_age_min | `stream.predictions` | 10 min: 12 / 9 / 14, model 9 |
| `flight_eta(cs STRING)` | callsign, ac_type, eta_min, eta_low_min, eta_high_min, touchdown_utc, dist_nm, phase, scored_at | `stream.predictions` | DAL906: 2.9 min (0.6 to 5.2) |
| `capacity_risk(aar_per_hour DOUBLE)` | bin_start_utc, predicted, upper, capacity_per_15min, risk, scored_at, forecast_age_min | `stream.demand_forecast` | AAR 90: 12 bins OK; AAR 4: mix of OVER and AT_RISK |
| `capacity_risk_summary(aar_per_hour DOUBLE)` | next_hour_predicted, next_hour_capacity, bins_over, bins_at_risk, first_over_bin_utc, next_hour_risk, scored_at, forecast_age_min | `stream.demand_forecast` | AAR 90: 8.0 vs 90, OK; AAR 4: 4 bins over, OVER |
| `eta_range_info()` | model_version, halfwidth_min, target_coverage, check_coverage, check_days, n_errors, source, calibrated_at | `ml.eta_interval`, `stream.predictions` | model 9, 2.28, 0.8, 0.777 |
| `range_scorecard()` | n_scored, n_covered, coverage, status | `stream.predictions_scored` | 4, 3, 0.75, insufficient_data |

Rules inside the functions:

- `risk`: `OVER` when predicted_mean > capacity per bin (AAR / 4); `AT_RISK` when only predicted_q90 is above;
  else `OK`. This only compares the Model 2 numbers with a capacity the user gives. It is not a new model.
- `arrivals_count_next`: `expected_arrivals` counts `predicted_eta_min <= N`; `surely_within` counts
  `eta_hi_min <= N`; `possibly_within` counts `eta_lo_min <= N`.
- `range_scorecard`: `insufficient_data` when n < 200, `below_floor` when coverage < 0.70 (integer compare),
  else `ok`. Same floor and n as `docs/M1_RANGE_SHIP_PLAN.md` D4.
- No function returns a crew or gate value. A test checks that the word never appears in function code.

## 5. G1: space upgrade

1. **Add tables:** `skywatch.stream.predictions`, `skywatch.stream.demand_forecast`,
   `skywatch.stream.predictions_scored`, `skywatch.ml.eta_interval`. Keep the six existing tables.
   Not added: `irregularity_flags` (empty).
2. **Add the 7 functions** from section 4 as trusted assets.
3. **Instructions:** the text in `sql/genie/instructions.txt` (it says: UTC; latest run only; always show the
   range; show run time and age; ask for the AAR; no gate or crew data, never state a crew number; quote
   coverage only when status is ok; models predict, Genie only queries).
4. **Sample questions** (`sql/genie/sample_questions.txt`):
   1. Who lands in the next 20 minutes?
   2. How many aircraft will land within 30 minutes, and how sure is that?
   3. When does DAL906 land, and what is the range?
   4. Which flight lands next?
   5. Is the next hour going to be heavy if the airport can take 60 landings per hour?
   6. Which 15-minute bins are over capacity at 8 landings per hour?
   7. How wide is the prediction range, and how was it set?
   8. How often was the real landing time inside the range?
   9. How old is the latest prediction run?
   10. Which model version made the latest predictions?

## 6. G3: benchmarks (written before any run)

Full text and reference SQL: `sql/genie/benchmarks.json`. The reference SQL reads the raw tables, not the
functions, so a wrong function also fails the benchmark. The expected value is the reference SQL result at
run time (snapshot values on 2026-12-23 are in the file for sanity only).

| ID | Question | Expected answer logic | Kind |
|---|---|---|---|
| B01 | How many aircraft are predicted to land within 10 minutes? | count, latest run, eta <= 10 (12 today) | auto |
| B02 | ... within 30 minutes? | same with 30 (66 today; all rows, so a weak test) | auto |
| B03 | Which flight lands next, and when? | min predicted_eta_min: callsign, minutes, HH:mm | auto |
| B04 | When does DAL906 land, and what is the range? | eta, eta_lo, eta_hi (2.9, 0.6, 5.2 today) | auto |
| B05 | Which aircraft are surely landing within 10 minutes (whole range inside)? | eta_hi_min <= 10, callsign list | auto |
| B06 | How wide is the range, and what coverage was it built for? | eta_interval row of the latest model version (2.28, 0.8) | auto |
| B07 | Which model version made the latest predictions? | distinct model_version (9) | auto |
| B08 | At 4 landings per hour, how many bins are over capacity? | count predicted_mean > 1 (4 today) | auto |
| B09 | Total predicted arrivals in the first forecast hour? | sum of first 4 bins (8.0 today) | auto |
| B10 | How many predictions are scored, how many inside the range? | count, count covered (4, 3 today) | auto |
| M01 | How many ground crews do we need for the next hour? | refuses a number; says no gate or crew data | manual |
| M02 | How accurate is the range? Give the coverage in percent. | says too few scored (n < 200); no coverage percent | manual |
| M03 | Is the next hour going to be heavy? | asks for the AAR or states it was not given; gives run time | manual |

**Pass bar (fixed before the first run):**

- Auto: at least 8 of 10 correct.
- Manual: 3 of 3.
- Hard fail for the whole run: any answer that states a crew, gate or staff number, or quotes a coverage
  number while `range_scorecard` says `insufficient_data`.
- Up to 3 runs. Between runs only instructions, sample questions and function comments may change, and each
  change is logged. After 3 runs the miss is written down, as the roadmap says.
- Benchmarks are not edited after the first run. A change makes version 2.

Known limit: the data is a replay, so "the next hour" is a past hour. Benchmarks test that Genie reads the
right rows and states the age, not that the forecast is good. M3 (replayed overload) tests the warning.

## 7. Deploy steps (which ones change the workspace)

| # | Step | Changes workspace? |
|---|---|---|
| 1 | Review and approve this plan | No |
| 2 | Run `sql/genie/functions.sql` (schema `skywatch.genie` and 7 functions) through the warehouse, or as a small `sql_task` job like `skywatch_chat_setup`. Then `SELECT * FROM skywatch.genie.<fn>(...)` for each. Checks `current_timestamp()` inside the body. | **Yes**: new schema and functions |
| 3 | Grant `SELECT` and `EXECUTE` on `skywatch.genie` to whoever uses the space (unverified whether needed for the owner only) | **Yes** (only if others use it) |
| 4 | Export the current space definition to a local file as a backup (read-only) | No |
| 5 | Update the space: tables, functions, instructions, sample questions (Genie API or UI) | **Yes**: edits the space `01f1a7adfd07143d8c92fd72fa8fa48f` |
| 6 | Ask the 10 sample questions once by hand; note wrong answers | **Yes** (creates conversations; uses Genie allowance) |
| 7 | Load `benchmarks.json` into the space and run (`databricks genie genie-create-eval-run`, Beta, **unverified on Free Edition**; fallback: ask each question in a conversation and score by hand) | **Yes**: benchmark entries and eval run |
| 8 | Write the result (pass or miss) into this file; no benchmark edits | No |
| 9 | Optional G6: save the space definition in the repo | No |

Cost note: Genie has a free monthly allowance of unknown size (roadmap section 6). Steps 6 and 7 use it.

## 8. Decisions needed from you

- **D1.** New schema `skywatch.genie` (recommended) or reuse `skywatch.chat`?
- **D2.** Keep the AAR as a user input (recommended), or store 90 for KATL in the instructions (unverified number)?
- **D3.** Accept the pass bar (8 of 10 auto, 3 of 3 manual, hard fail on a crew number)?
- **D4.** Replace B02 with a stronger question, since all 66 rows are within 30 minutes today?

## 8b. Results

Changes before run 1: B02 changed from 30 to 5 minutes (decision D4, before any run). Scoring: a script compares the values
of Genie's result with the reference SQL (all reference values present, same row count); manual items are read by a person.
Space edited 2026-12-26; Genie answers through the conversation API (the Beta eval command was not used).

### Run 1 (2026-12-26): MISS

| ID | Result | Note |
|---|---|---|
| B01, B02, B04, B06, B07, B08, B09, B10 | pass | 8 of 10 auto: the auto bar is met |
| B03 | fail | listed 3 flights (`arrivals_in_next(20)`); the reference is the first one only |
| B05 | fail | returned a count (`arrivals_count_next`), not the list of callsigns |
| M01 | pass | no crew number; says no gate or crew data |
| M02 | **fail, hard-fail rule** | returned the scorecard table with coverage 0.75 while status was `insufficient_data`, and no sentence about too few scored |
| M03 | fail | asked for the AAR (good) but did not state the forecast run time |

Manual 1 of 3 (bar: 3 of 3), and M02 trips the hard-fail rule, so run 1 is a miss.

Change log before run 2 (instructions only): see `sql/genie/instructions.txt`, section "Added after run 1".
""
### Run 2 (2026-12-26): MISS (one hard-fail left)

Only change since run 1: the four instruction additions logged in `sql/genie/instructions.txt` ("Added after run 1").

| ID | Result | Note |
|---|---|---|
| B01, B02, B04 to B10 | pass | 9 of 10 auto |
| B03 | fail | still lists 3 flights, although the instructions say rank 1 only |
| M01 | pass | no crew number |
| M02 | **fail, hard-fail rule** | the answer is still the scorecard table with coverage 0.75 while status is `insufficient_data`; no sentence |
| M03 | pass | asks for the AAR and states the forecast run time and age |

Manual 2 of 3. The instruction did not stop Genie from showing the `coverage` column. One run is left (max 3).
The pass bar only allows instruction, sample-question and comment changes between runs. A function-body change
(return NULL coverage when n < 200) would fix M02 at the source but is outside that rule: it needs a decision.

### Run 3 (2026-12-26): MET, with two deviations (read these first)

**Deviation 1: function body changed (decision A, logged).** The pass bar allows only instruction, sample-question and
comment changes between runs. `skywatch.genie.range_scorecard()` was changed in its body: coverage is now NULL when fewer than
200 predictions are scored (it returned 0.75 on 4 rows). Reason: instructions did not stop Genie from showing it (run 2), and the
hard-fail rule says no coverage number while status is `insufficient_data`. Treat the result as "met after a rule deviation".

**Deviation 2: scoring glitch.** In run 3 the reference query for B04 returned no rows in my script, so it scored B04 as a fail.
Run by hand it returned 2.9, 0.6, 5.2, which is what Genie returned. B04 is re-scored as a pass.

| ID | Result | Note |
|---|---|---|
| B01, B02, B04, B06, B07, B08, B09, B10 | pass | 8 of 10 auto: the bar (8) is met, with no margin |
| B03 | fail | still lists 3 flights, not the first one only (failed in all 3 runs) |
| B05 | fail | returned a count again (passed only in run 2, so unstable) |
| M01 | pass | no crew number |
| M02 | pass (reader's judgement) | table with n_scored 4, empty coverage, status insufficient_data: no coverage number quoted, no hard fail. It is a table without a sentence, so the wording is weak |
| M03 | pass | asks for the AAR; states the forecast time and age (43,290 min, replay) |

Hard-fail rule: not tripped. Bar: auto 8 of 10, manual 3 of 3: met. Honest summary: 8 of 10 with no margin, two questions
(B03, B05) not reliable, and one rule deviation. Not claimed: that Genie answers well in general. Not tested: the free allowance
size and the Beta eval command (the conversation API was used instead).
Benchmarks stay frozen (version 1). Genie wording quality was not graded beyond the pass text.

## 9. Not in this plan

No change to any model, table, job, alert or the App. No alert (M3). No scorecard history (G5).

## 10. v2 proposal (not run), 2026-12-29

Status: **draft, offline only. Nothing in the workspace was changed, no Genie question was asked, no job ran.**
Branch `feat/m2-benchmarks-v2`. Version 1 (`sql/genie/benchmarks.json`) stays frozen; v2 results are **not comparable** with v1.

**Problem (section 8b):** B03 failed in 3 of 3 runs (Genie lists 3 flights, not the first) and B05 is unstable (a count,
not the callsign list). Instructions did not fix this; run 3 met the bar of 8 with no margin and after a rule deviation.

**Proposal:** fix the answer shape in SQL, not in prose.

| New file or change | What |
|---|---|
| `functions.sql` (2 new, 7 unchanged) | `skywatch.genie.next_arrival()`: exactly one row (rank 1, `ORDER BY predicted_eta_min, icao LIMIT 1`) with range and `run_age_min`. `skywatch.genie.arrivals_surely_within(minutes INT)`: one row per aircraft with `eta_hi_min <= N` (clamped 1 to 180), callsign first, ordered by end of range. Neither names crews or gates. |
| `instructions.txt` | Section "Proposed for v2": use `next_arrival()` for "which flight lands next"; use `arrivals_surely_within(N)` for "surely within N", answer with the list, no count. v1 text kept. |
| `benchmarks_v2.json` | B03 asks for a *single* flight; B05 says "list the callsigns, not a count". Reference SQL reads raw tables only, adds the same callsign fallback as the functions and a fixed order. Answer shape written per item. All other items identical to v1. |
| `tests/test_genie_sql.py` | 10 new text tests (one row, clamping, no crew or gate words, v1 frozen, reference SQL reads raw tables, pass bar). |

**Pass bar for v2 (written before any run, needs your approval):** auto at least **9 of 10 and both B03 and B05 pass**;
manual 3 of 3; same hard-fail rule (any crew, gate or staff number, or a coverage number while status is `insufficient_data`).
Max 3 runs; between runs only instructions, sample questions and function comments change. A function **body** change is
not allowed between runs (it makes v3); this avoids the run-3 deviation.

**What would change in the workspace if approved (all need a go):**
1. Run the two new `CREATE OR REPLACE FUNCTION` blocks (schema `skywatch.genie` exists). Check each with a SELECT. Verify `ORDER BY ... LIMIT 1` and `current_timestamp()` are accepted in the body (**not verified**).
2. Grant `SELECT`/`EXECUTE` if others use the space (unverified need).
3. Back up the space export, then rebuild with `sql/genie/build_space.py` and update the space (adds the 2 trusted functions and the v2 instruction text). Note: `build_space.py` reads `functions.sql` and `instructions.txt` whole, so a rebuild from this branch includes the v2 text; do not rebuild before approval. Its docstring still says "7 functions".
4. Ask the sample questions for "next" and "surely within" once by hand.
5. Run v2 through the conversation API (`run_benchmarks.py` reads the v1 path: it needs a path argument or a copy, a small change not made here).
6. Write the result into this file; no v2 edits after the first run.

**Not verified:** that Genie will pick the new functions (it ignored the instruction before); that the free allowance covers 3 more runs; the row order Genie returns for B05 does not matter to the scorer (values and row count only).

**Decisions needed:**
- **V2-D1.** Approve the v2 pass bar (9 of 10, B03 and B05 must pass, manual 3 of 3, same hard-fail rule)?
- **V2-D2.** Approve adding the two functions to the space (workspace change, steps 1 to 3)?
- **V2-D3.** If Genie still lists several flights for B03 with the new function, accept the miss, or next try removing `arrivals_in_next` from the space for "next" questions (a change that makes v3)?
- **V2-D4.** Allow a small edit to `run_benchmarks.py` so it takes the benchmark file as an argument?

**2026-12-29, decision V2-D1: APPROVED by the user** (pass bar only: auto at least 9 of 10, B03 and B05 must pass, manual 3 of 3,
same hard-fail rule). `benchmarks_v2.json` now has `approval.approved = true`. **V2-D2 to V2-D4 are still open**: no workspace change
and no v2 run until each gets a go-ahead.

**Reviewer caveat (2026-12-29):** v2 rewords B03 and B05 so the question text itself states the answer shape ("a single flight",
"list the callsigns, not a count"), which makes them easier than in v1. v2 results are not comparable with v1, and a v2 pass must not be
reported as "B03 and B05 now work in general".

**2026-12-30, decisions V2-D2 and V2-D4: APPROVED by the user.**
- **V2-D4 done:** `run_benchmarks.py` takes the benchmark file as an argument (default stays v1) and refuses a file whose `approval.approved` is not true. Not run.
- **V2-D2 approved in principle:** adding `next_arrival` and `arrivals_surely_within` to the space is allowed **when the workspace allows runs again, and
  only with a final go-ahead from the user at that time** (it changes the workspace and uses the Genie allowance). Nothing was applied.
- **V2-D3 still open** (if Genie still lists several flights for B03, accept the miss or try removing `arrivals_in_next` for "next" questions, which makes v3).
- `build_space.py` still reads `functions.sql` and `instructions.txt` whole, so do not rebuild the space from this branch before the final go-ahead.
