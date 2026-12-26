# M3 warnings plan (code part: B3 monitor fixes, B1 coverage check)

Written 2026-12-23. Goal of M3 (docs/roadmap_fde.md section 4): a warning arrives **before** something happens.
This note covers only the monitor part. B2 (alert on forecast above capacity), C3, G4, G5 are not in it.
Nothing here is deployed or run. Rules are written before any alert is turned on.

## 1. What B3 is (not defined in the roadmap; chosen from reading `src/monitor.py`)

`docs/CAPABILITIES_ROADMAP.md` has no B3. `docs/roadmap_fde.md` only says "B3 (monitor fixes)" and
`docs/M1_RANGE_SHIP_PLAN.md` section 7 says the SQL Alert "stays in the monitor-fix item". Fixes found:

| # | Fix | Why | Chosen |
|---|---|---|---|
| 1 | A skipped check writes an `insufficient_data` row (drift, performance, volume, coverage) | Read-only query: `model_health` holds 2 rows ever, both `freshness`. Drift, performance and volume skipped silently (print only). A silent job looks like a healthy job. | yes |
| 2 | Volume compares today's count with the part of the day that has passed | The 00:00 UTC run compares an empty day with a full median day, so it says "low volume" every day (false alarm). | yes |
| 3 | Performance guards a registered MAE <= 0 or missing | Division by zero or nonsense percentage. | yes |
| 4 | A NaN PSI becomes `insufficient_data`, not `unknown` | `unknown` is a severity no rule reads. | yes |
| 5 | Explicit Spark schema for `model_health` writes | Skip rows have `value = NULL`; Spark cannot infer a type from None. | yes (needed by 1) |
| 6 | Freshness on replayed data | The demo data ends 2026-12-01, so freshness is always `significant` (it is the only row type ever written). Any alert on freshness fires forever. | **no**, open question (section 5) |

Pure logic is in `src/lib/monitor_rules.py`; `src/monitor.py` only reads tables, calls it and writes rows.

## 2. The coverage rule (B1)

Decisions D1-D4 of docs/M1_RANGE_SHIP_PLAN.md apply.

- **Live check** (`coverage_live`): over the drift window (7 days), rows of `predictions_scored` for the current
  `@champion` version with `covered IS NOT NULL`. Value = covered rows / rows.
- **Floor and minimum n:** `significant` when coverage < 70 % and n >= 200. Integer compare, so 69.9 % is low and 70.0 % is not.
- **Below n = 200:** severity `insufficient_data`, value NULL. It is shown as "not enough data", never as OK, and it never alerts.
- **Per-day rows** (`coverage_day:<date>`): severity `info` (or `insufficient_data` under 20 rows). They show one bad day. They never alert alone.
- **Replay check** (`coverage_replay`): the check coverage that `calibrate_interval` stored in `ml.eta_interval` for the champion version
  (v9: 0.7766 on 3 days it had not seen). Same floor. It is a stored value, not a new scoring (the row says so). It has no n (not stored;
  the run reported 72,742 rows), so only the floor applies. Re-scoring the same 3 days would give the same number; the data ends 2026-12-01.
- Which rows count: only rows that had a range shown. A row without a range is NULL, not "not covered".
- Window caveat: the live window is by `scored_at`, as the performance check is.

## 3. What an alert is, and what is not

- Only `severity = 'significant'` may alert. `info`, `none`, `insufficient_data` never do.
- The SQL Alert is **not created** by this change. It needs the user's approval (section 6).
- Proposed alert condition, for the later step: a `significant` row for `check_type in ('coverage','performance','feature_drift')`
  newer than the last run. `volume` and `freshness` stay out until open question 1 is settled.

## 4. How false alarms are counted (before any alerting)

Definition: a **false alarm** is a `significant` row that, on review, was not a real problem. A **missed warning** is a real problem with no `significant` row.

1. Keep the list: each `significant` row (check_type, metric, value, time) gets a verdict: `real`, `false`, or `unclear`, written by the user, with one line of reason.
   Reviewing is done on the `model_health` rows; no new table is made without approval.
2. Replay test first: run the monitor rules on stored history where the answer is known. Examples: v9 coverage per check day
   (2026-11-01 = 0.705 sits 0.5 point above the floor; a 70 % floor must not fire on it, and a 71 % floor would). Count rows `significant` vs known-good days.
3. Measure per check type: false alarm rate = false / (false + real). Report with the count behind it. Under 5 reviewed alarms, say "too few to rate".
4. Two known false-alarm sources are fixed in code: the 00:00 volume run (fix 2) and thin-data readings (`insufficient_data`, floor with n >= 200).
5. Rule for turning alerting on: two weeks of rows in `model_health`, every `significant` row reviewed, and for the types to alert on
   no known false-alarm source left. This is a proposal; the user decides.
6. Honest limit: the demo has almost no live scored rows (4 rows with `covered` on 2026-12-15), so live coverage will mostly say `insufficient_data`.
   That is the correct output. The replay row is the only coverage reading with data today.

## 5. Open questions (user)

1. Freshness on replay data is always `significant`. Options: (a) keep it out of the alert; (b) check freshness against the replay end date; (c) turn it off while the data is replayed.
2. Is the floor 70 % right as a *warning*? v9 sits at 77.7 % overall and 70.5 % on 2026-11-01. A warning that arrives only after coverage is below the floor is late; a
   second level (for example "watch" at 74 %) would warn earlier but adds false alarms. Not built.
3. The replay row has no n. Store `check_n` in `eta_interval`? That is a table change (needs approval).
4. `monitor.py` job params: new widgets `coverage_floor_pct` (70) and `min_coverage_rows` (200) have defaults in the notebook; they are not yet in `resources/skywatch.monitor.job.yml`.

## 6. Needs user approval (not done)

- `databricks bundle deploy` (monitor notebook, new lib file).
- One monitor run (`skywatch_monitor`, writes rows to `skywatch.ml.model_health`; schema unchanged, `mergeSchema` stays on).
- Creating the SQL Alert and notification route.
- Unpausing the 6-hour schedule.

## 7. Tests

`tests/test_monitor_rules.py` (20 tests): coverage floor, n = 199 / 200, exactly 70 %, per-day never alerts, replay row, volume by day fraction
and boundaries, skip row shape, performance guards, NaN PSI, and a source-text pin of the notebook wiring. Mutation checks: 10 breakages;
3 survived at first (boundary at 20 day-rows, exactly +20 %, exactly 3 prior days); boundary tests were added and now catch them.
The notebook itself was not run (no Spark locally): unverified beyond a syntax parse and ruff.
