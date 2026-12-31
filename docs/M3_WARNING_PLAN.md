# SkyWatch: M3, it warns me (alert on a forecast overload)

Status: **groundwork, 2026-12-29. The rule and its judge are written as tested code. Nothing is deployed, scheduled or sent.**
Milestone M3 of `docs/roadmap_fde.md`. Story: *a model predicts, an alert warns, Genie explains.*
Written before any alert is turned on, as the roadmap requires.

## 1. Goal

Tell the arrivals supervisor, by email, that the Model 2 forecast shows more arrivals than the airport can take in the
next hour, early enough to act, and count honestly how often that warning was wrong.

**Design rule:** the models predict; the alert only compares the Model 2 forecast with a capacity the user gives.
SkyWatch has **no gate or crew data**: the alert never states a crew or gate number, and says "the forecast is above
capacity", not "you need more crew".

## 2. Facts (from `docs/M2_GENIE_DESK_PLAN.md` §2 and `docs/M1_CHECKS.md`; not re-checked today, the workspace was refusing runs)

1. An SQL Alert **can email on Free Edition**: tested 2026-12-26 with a `SELECT 1` alert created by
   `databricks alerts-v2 create-alert`; it reached TRIGGERED and the mail arrived (M1 finding B2).
2. `skywatch.stream.demand_forecast` (Model 2) is **appended** to by `score_demand.py`: columns `bin_start_ts, horizon_step,
   arrivals_so_far, predicted_q10/q50/q90/mean, scored_at`. Today it holds **one run** (12 bins, 2026-11-27 replay, first-hour
   total 8.0). There is no history to judge a rule against yet.
3. The AAR (landings per hour the airport can take) is **not known**. `chat_tools.sql` uses 90 for KATL; that is
   unverified. At 90 per hour the capacity per 15-minute bin is 22.5, and the one forecast run in the table is far below it.
4. `skywatch.genie.capacity_risk_summary` (M2 branch) calls the next hour `OVER` when **any one** bin is over capacity or the
   hourly sum is over the AAR. The alert below is **stricter on purpose** (2 bins), to cut false alarms. The two must not be
   confused: Genie says "heavy", the alert says "warn".
5. Actual arrivals per 15-minute bin can come from `skywatch.stream.gold_touchdowns` (confirmed touchdowns). Not yet queried.

## 3. The rule (frozen before any run) — `src/lib/warning_rule.py`

Capacity per bin = AAR / 4. Look at the **first 4 bins** (one hour) of the **latest** forecast run.

| State | When | Notifies? |
|---|---|---|
| `warn` | at least **2** of the 4 bins have `predicted_mean` **strictly greater** than capacity | **yes** |
| `watch` | some bin has `predicted_mean` or `predicted_q90` above capacity, but fewer than 2 are over | no (shown only) |
| `ok` | no bin in the window has even `predicted_q90` above capacity | no |
| `stale` | the latest run is **older than 30 minutes** | no, and **never shown as ok** |
| `no_forecast` | no run or no bins | no |

**Sending (version 2, 2026-12-31):** a message goes out **once**, when a warning **starts** (the previous state was not `warn`). **No reminder** while it stays on. Nothing else sends. A warning after a `stale` or `watch` gap is a new warning and sends again.
~~Version 1 (superseded): a reminder every 30 minutes while it stays on.~~ Dropped by the user on 2026-12-31 after the Gate B reminder email never arrived (section 10).

Decision D2 values, fixed now: window 4 bins, min 2 bins, max age 30 min (the 30-minute cooldown was removed in version 2). They are arguments in code, so a later
change is a new, logged version of this plan, not an edit after the first run.

## 4. How false alarms are judged — `judge()` and `replay()`

For each message, its **window** is the 4 bins it looked at.

- **True:** at least one window bin that starts **after** the message really had more arrivals than capacity (strictly greater).
- **False:** every later window bin has a count and none was over.
- **Unjudged:** a later window bin has no count (data gap). Unjudged messages are reported, never counted as true or false.
- An **overload bin** (actual > capacity) is **caught** if some message sent before it had that bin in its window, else **missed**.
- Reported: `precision = true / (true + false)`, `recall = caught / overloads`, `false per day`, each `None` when its
  denominator is 0 (no ratio is invented).

A warning that arrives after the overload began does not count for that bin.

## 5. Pass bar (fixed before the first run)

| Gate | What | Bar |
|---|---|---|
| A. Offline | `tests/test_warning_rule.py` (23 tests; 12 deliberate breakages of the rule: 10 were caught at once, 2 survived until two tests were added, now all 12 are caught) | all pass |
| B. Replayed overload on the workspace | one injected overload (forecast rows written to a **separate test table**, labelled REPLAY, never into `demand_forecast`), AAR chosen so it crosses capacity | an email **arrives**; exactly the notifications the replay in the test file predicts (one at the start, reminders only after 30 min); a quiet replay sends **nothing** |
| C. Real history | precision, recall, false per day, with n, once at least **7 days** of forecast runs with actual counts exist | **report only**: there is no honest threshold before seeing n; fewer than 7 days is written as `insufficient data` |

Not claimed until Gate C has data: that the rule works on real traffic. Gate B proves the plumbing, not the rule's value.

## 6. Steps and what each changes

| # | Step | Changes workspace? |
|---|---|---|
| 1 | Review this plan; decisions D1 to D4 below | No |
| 2 | Pure rule, judge and replay as tested code (**done**) | No |
| 3 | A small job or script that builds the `runs` and `actual_by_bin` inputs from `demand_forecast` and `gold_touchdowns` and prints the judged result (print-only) | No (reads) |
| 4 | The alert's SQL: count bins with `predicted_mean > :aar/4` among `horizon_step < 4` on the latest run, and the run age; `warn` when count >= 2 and age <= 30 min. Plus a separate **staleness** check row in `model_health` | **Yes** (new alert, new check) |
| 5 | Gate B: replay table, one run, one email | **Yes** (test table, alert run, one email) |
| 6 | Turn on a schedule (see D4) only after Gate B passes | **Yes** (compute quota) |
| 7 | Write results, including misses. Article | No |

## 7. Decisions needed from you

- **D1. The AAR.** Real AAR is unknown (90 is unverified). Proposal: the alert reads it from one named setting you give; the replay uses a
  lowered AAR, labelled as a replay. Which number for the real alert?
- **D2. Rule values** (4 bins, 2 over, 30 min stale, 30 min cooldown): accept, or change them **before** any run?
- **D3. Route:** email to the workspace user only (verified). Other destinations are not checked.
- **D4. Schedule:** an alert evaluating every N minutes keeps a warehouse running and uses Free Edition quota. Proposal: no schedule until Gate B
  passes, then only during demo windows. Is that acceptable?
- **D5.** Should "watch" ever notify? Proposal: no (it would double the messages).

## 8. Not in this plan

No change to Model 1 or Model 2, the App, the chat or the Genie space. No crew or gate numbers. No other notification routes.

## 9. Progress log

**2026-12-29 (lane A, offline only; nothing run on the workspace, nothing deployed).**
- Step 3 written, **not run**: `src/lib/warning_inputs.py` (`build_runs`, `build_actual_by_bin`; a bin with no data is absent, zero only for
  declared `covered_days`), print-only notebook `src/m3_replay_report.py` and job `resources/skywatch.m3replayreport.job.yml` (on demand,
  no schedule, `aar` has no default, `write=true` is refused). `databricks bundle validate -t dev`: OK. The notebook was never executed,
  so its Spark/pandas conversion is untested against real tables.
- Step 4 **drafted as text only**: `sql/m3/alert.sql`, marked NOT DEPLOYED; `tests/test_m3_alert_sql.py` pins its thresholds to
  `lib/warning_rule.py`. The alert, the staleness `model_health` row, the cooldown/reminder behaviour and the AAR setting are **not built**.
- Not done: Gate B, Gate C, any query of `demand_forecast` / `gold_touchdowns`, any decision D1 to D5.
- Tests: 425 pass (new: 18 inputs, 4 alert SQL, 3 notebook/job); ruff clean.

## 9. Decisions (2026-12-30, user)

- **Lane A merged** (`feat/m3-inputs`: replay inputs, print-only report notebook and job, draft alert SQL; none of it run or deployed).
- **D2 accepted as drafted and now frozen:** window 4 bins, at least 2 bins over capacity, forecast stale after 30 min, reminder every 30 min.
  A change is a new, logged version of this plan, not an edit after the first run.
- **Still open:** D1 (the real AAR; 90 is unverified), D3 (route: email only, as drafted), D4 (no schedule until Gate B passes), D5 (a "watch" never notifies).
  The alert SQL parameter style (`:aar`) and the reminder via the alert's own re-notify setting are unverified on the workspace.

### Decisions (2026-12-30, user), second round
- **D1 (the AAR): replay only for now.** No real alert yet. The replay test uses a lowered AAR, labelled as a replay; the real value stays open
  (90 in the chat tools is unverified and is not used).
- **D3 accepted:** email to the workspace user only (verified in M1). **D4 accepted:** no schedule until the replayed-overload test (Gate B) passes.
  **D5 accepted:** a `watch` state never sends a message.
- All of D1 to D5 are now decided. Still unverified on the workspace: the `:aar` parameter style in the alert SQL, and the reminder via the alert's own
  re-notify setting. Nothing in this plan has been deployed or sent.

## 10. Progress

### 2026-12-31: Gate B pieces built offline, NOT RUN (needs the user's go-ahead; the user must confirm the emails)
- **Built:** `src/lib/gate_b.py` (pure) and `scripts/m3_gate_b.py` (driver, untested against the workspace), 16 tests in `tests/test_m3_gate_b.py`, 16 deliberate breakages: 15 caught at once, 1 survived (the view's
  `scored_at` as a date instead of a timestamp) and now has a test. Suite 441, `ruff` clean.
- **What it would create (all named `m3_gate_b_*`, labelled REPLAY, removed by `cleanup`):** a 12-row bins table, a view that always says "scored a minute ago" (so the 30-minute stale rule cannot fire during the test),
  and one SQL alert on that view. **The real `demand_forecast` is never named.** The alert query is the reviewed `sql/m3/alert.sql` with exactly two substitutions (the test view, and the replay AAR 60 for `:aar`),
  wrapped to return a numeric `warn_flag`. Replay AAR 60 means capacity 15 per 15-minute bin: a lowered, labelled value, not a claim about KATL.
- **The run (frozen bar from section 5, made concrete):** evaluate every 5 minutes; hold the overload state for 35 minutes; **expected emails: exactly 2** (one when the warning starts, one reminder at 30 minutes; none at
  5, 10, 15, 20, 25 minutes); then switch to the quiet state and watch two more evaluations: **expected emails: 0**, and the alert reading OK. Then `cleanup`. About 55 minutes of warehouse time and **2 emails to the workspace user's
  own address** (looked up at run time, never stored in the repo). The user confirms how many emails arrived and when; the alert's state history is read through the API but does not prove delivery.
- **Unverified until the first call:** the Alerts v2 field names in the request body, the `retrigger_seconds` behaviour as a 30-minute reminder, and whether a SQL alert notifies on a fresh TRIGGERED state at its first
  evaluation. A wrong field name fails harmlessly at creation. Cost class: counts as **one ledger run** for the whole test, with about 12 alert evaluations noted next to it.
- **Pass bar (frozen, section 5, Gate B):** an email arrives; exactly the emails above; the quiet replay sends nothing. A miss is recorded as a miss.

### 2026-12-31: Gate B started on the workspace (user approved; ledger run 6, logged before the start)
- **Two defects the first live calls exposed, both in my offline build, both fixed with tests (443 pass):** (1) the table statement was a `CREATE OR REPLACE TABLE` with a column list before `AS SELECT`, which Databricks refuses (nothing was created); it now casts the types in the SELECT. (2) The alert body used `empty_result_state: UNKNOWN`, which the API refuses at creation; it is now `OK` (an empty result means no warning). The driver also now prints the workspace's error text.
- **Setup and alert:** table and view created (`m3_gate_b_bins`, `m3_gate_b_forecast`, REPLAY, overload state); the alert query read back by SQL returned `bins_over=2, run_age_min=1, warn_flag=1` as designed; alert `219708558088257` created 10:17:44 UTC, ACTIVE, every 5 minutes.
- **Schedule:** evaluations at :00 and :05 of each 5 minutes; expected email 1 at 10:20, none until the 30-minute reminder at about 10:50, then switch to quiet at 10:55, two quiet evaluations (11:00, 11:05), cleanup at 11:07 UTC.
- **State history (read through the API, every minute):** evaluations at about :x0 and :x5 of each 5 minutes. TRIGGERED from the first evaluation (10:20:28 UTC) through 10:55:25 (the switch to quiet was made at 10:55:32, so that evaluation still saw overload); **OK at 11:00:23 and 11:05:26** on the quiet replay. Alert `ACTIVE` throughout.
- **Emails (user-confirmed so far):** email 1 arrived **10:20** UTC. Expected from the design: exactly one more, the 30-minute reminder at about 10:50, and none after the switch to quiet. **Total: 1. The user reports the second email (the 30-minute reminder, expected about 10:50) never arrived.**
- **Cleanup verified:** the alert is gone, and no `m3_gate_b*` table or view remains in `skywatch.stream`. The real `demand_forecast` was never read or written.
- Not proven by the state history: delivery (only the user's inbox shows that).

### 2026-12-31: Gate B RESULT: **MISS (not passed)**
- **Frozen bar (section 5):** an email arrives; exactly the emails the design predicts (one at the start, one reminder at 30 minutes); the quiet replay sends nothing.
- **Observed:** email 1 arrived at 10:20 UTC (the chain works end to end: rule, alert query, SQL alert, email). **Email 2 (the 30-minute reminder) did not arrive.** After the switch to quiet no email arrived (as designed), and the alert read OK at 11:00 and 11:05. So: 2 of 3 parts met, the reminder part missed. **Per the bar this is a miss, not a pass.**
- **Cause: unknown.** The alert is deleted, so its stored notification settings cannot be re-read (my status print left that block out: a gap in my logging). What I do know: the request sent `retrigger_seconds: 1800` and the API accepted it. Candidate explanations, none verified:
  1. the API stores or applies `retrigger_seconds` differently from my reading (a minimum, a different unit, or ignored for a continuously TRIGGERED alert);
  2. the 30-minute boundary: the reminder evaluation at 10:50:28 was exactly 30:00 after the first at 10:20:28 and may have fallen just short, but the next evaluation (10:55:25) should then have sent it, which argues against this alone;
  3. the reminder was sent and lost or filtered on the delivery side (the state history cannot show delivery).
- **What this means for the plan:** the first-warning path is proven; **the reminder behaviour is not**. D4 stands: **no schedule until Gate B passes.** Options: (a) rerun once with the notification settings read back before the run, and a shorter reminder interval to cut the run to about 35 minutes; (b) drop the reminder from the design and rely on the first email plus the App's warning state, noting the change; (c) leave Gate B open. This needs the user's decision and, for (a), a ledger run (would be #7).
- **Not claimed:** that the warning works on real traffic (that is Gate C), or that reminders work.

### 2026-12-31: Decision (user): drop the 30-minute reminder for now
- **Decision:** the second (reminder) email is removed from the design. The warning sends **one email when it starts**; the App shows the warning state meanwhile. No rerun now.
- **How this is recorded:** the original Gate B bar (exactly 2 emails) was **missed**, and that stays on the record. Dropping the reminder is a **design change made after a miss**, not a pass of the original bar. What was proven: the first-warning email and the quiet replay (no email, alert OK). What was not proven and is now out of scope: reminders (the `retrigger_seconds` behaviour is unexplained).
- **Open for the user:** does the reduced bar (one start email, nothing on a quiet replay) count as Gate B for rule D4 ("no schedule until Gate B passes")? Until the user says so, **no schedule is turned on.**
- **Needed if the reminder is dropped:** `COOLDOWN_SECONDS` and the cooldown rule in `lib/warning_rule.py` become unused (the alert should not re-notify); a follow-up offline change with tests, not done yet.

### 2026-12-31: cleanup done offline (rule version 2: one message per warning), nothing run or deployed
- **Code:** `lib/warning_rule.py`: `COOLDOWN_MIN` and the `cooldown_min` arguments are gone; `should_notify(prev_state, state)` is now `state == warn and prev != warn`; `replay()` no longer tracks the last send. `lib/gate_b.py`: `COOLDOWN_SECONDS` replaced by `RETRIGGER_SECONDS = 24 h` (the alert's own re-notify setting; its meaning is **unverified**, and a day is a bound that can only send less often than the old 30 minutes did); `expected_notifications("overload", 35)` is now `[0]`. `sql/m3/alert.sql`: comment updated.
- **Tests (445 pass, `ruff` clean):** the cooldown tests became "one message per warning, none while it stays on, a returning warning sends again, the cooldown name no longer exists". 9 deliberate breakages (notify every warn evaluation, watch notifies, notify only after ok, wrong prior states, retrigger back to 1800 or 60 s, forgetting the previous state, notify on ok, treating quiet as warn): **all 9 caught**.
- **Not changed and still true:** the first-warning path is proven on the workspace (email 1 at 10:20 UTC), the quiet replay sent nothing. **Not proven:** that the alert, left running, stays quiet after its first email; with `retrigger_seconds` at a day that is expected but unverified until a longer run. **No schedule is turned on**; whether the reduced bar counts as Gate B for rule D4 is still the user's call.
