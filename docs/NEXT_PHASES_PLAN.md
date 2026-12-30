# SkyWatch: how to build further on Databricks Free Edition

Written 2026-12-30. **A proposal for the user's decisions, not an approval.** Nothing below is run, scheduled or deployed unless a line says so.
It adds to `docs/CAPABILITIES_ROADMAP.md` and `docs/roadmap_fde.md` (branch `feat/m1-range-ship`); it does not replace them.
Facts come from the repo docs and from read-only checks of the workspace on 2026-12-30; anything not checked is marked *unverified*.

## 1. Where we are

| Area | State | Evidence |
|---|---|---|
| Model 1 (time to touchdown) | LightGBM champion v9, test MAE 1.139 min against 5.847 for distance / speed; promotion gate with audit; a Transformer challenger was blocked twice | `MODEL_CARDS.md`, registry tags |
| Prediction range | stored width 2.277 min for v9; coverage 77.7 % on 3 check days (target 80 %); shown on the App map tooltip and in the ops briefing (**deployed, user-confirmed**); replay coverage rows written | `M1_RANGE_SHIP_PLAN.md` |
| Range in the chat | **parked**: the range items pass, the golden bar was missed by one point on the flaky `doc-05` / `doc-06` pair | `M1_RANGE_SHIP_PLAN.md` |
| Model 2 (demand) | climatology champion, MASE 0.79 | `ML_ROADMAP.md` |
| Data | 44 touchdown days from 2023-01-01 to 2026-12-01: 38 usable, 6 thin (`gold_day_quality`, created 2026-12-30). **No live data since 2026-12-01**: the poller is paused; every schedule in the workspace is `PAUSED`. The latest prediction run is a 64-aircraft single-snapshot replay | workspace read-backs |
| Built, not run | M3 warning rule, replay inputs and draft alert SQL; Genie desk v2 (pass bar approved); smoothing experiment (spec frozen, 9 fits); the opt-in thin-day filter; a filtered retrain was started 2026-12-30 | branches below |
| Platform | job triggering was refused from about 12-27 until 12-30 ("disabled temporarily", cause unknown) and worked again from 05:14 UTC on 12-30 | CLI output, run history |

## 2. Free Edition limits that shape every choice

| Limit (source) | What it does to the plan |
|---|---|
| Serverless compute only; concurrent serverless starts wait for each other (645 to 705 s set-up each when three ran in parallel; `CAPABILITIES_ROADMAP.md` §2) | Run workspace jobs **one at a time**. Parallel work stays offline (the lanes). |
| Daily compute quota, and the job-trigger hold seen 12-27 to 12-30 (cause **unverified**) | Every run is budgeted and logged. Prefer print-only first. Ask before spend. |
| Max 3 Apps; an App stops itself about 24 h after it starts (`ML_ROADMAP.md`) | Start the App for a check or a demo, then let it stop. No always-on promises. |
| Genie has a monthly allowance (about 150 DBUs per user, `ML_ROADMAP.md`), then pay-as-you-go; the real size is **unverified** | Genie benchmark runs are rationed and counted. |
| No custom model serving, no online tables | Batch scoring to Delta; the App loads the model in-process. |
| No commercial use | SkyWatch stays a demo of a business case. |
| Heavy history download (about 9 GB a day at 60 s cadence) is too big for the platform quota | Monthly backfill stays off-platform (`scripts/backfill_local.py`). |
| Personal access token expires; the Claude GitHub App must stay installed | Calendar reminder for rotation; check access before each session. |

## 3. Operating rules (keep these)

1. **Write the rule before the run**: bar, windows, seeds, held-out days. A change after a result is a new version of the plan.
2. **Additive first**: new tables and jobs; no change to an existing gold table, model alias or schedule without a decision.
3. **Ask before spend**: `bundle validate` is free; anything that starts a job, warehouse or App needs a go-ahead. One workspace-touching action at a time.
4. **Label replays as replays.** The data is from December; nothing may read as live.
5. **Claim a feature only after it ran on this workspace**; say what failed or is missing.
6. **Lanes (parallel sessions) do offline work only**, on their own branches; I review, run tests and check for stray workspace calls before anything merges.

## 4. Tracks

Quota class: **Q0** offline, **Q1** under 5 min of serverless, **Q2** 5 to 20 min, **Q3** longer or repeated. Priority P0 now, P1 next, P2 when its trigger fires, P3 parked.

### Track 1: quota and platform control (P0)
| # | Step | Class | Done when |
|---|---|---|---|
| 1.1 | **Usage ledger.** `system.billing.usage` is readable (M1 finding D2). A small job or notebook writes a daily usage row; every workspace-touching run is logged in the plan with its cost | Q1 | one week of daily rows; the next run can be planned against it |
| 1.2 | **Find the trigger-hold cause.** Keep a dated log of refusals; check the usage page and account status; open a support request with the organization id if it recurs | Q0 | cause named, or a documented "unknown, recurs / does not recur" |
| 1.3 | **Schedule governance.** Schedules stay paused; use **collection windows** (Track 2) instead of always-on | Q0 | the rule is written in `RUNBOOKS.md` |
| 1.4 | **Setup script proof.** Start one fresh session on the `skywatch` environment and run `databricks version` and the test suite | Q0 | the script ran unaided |
| 1.5 | **Token rotation** reminder in the calendar | Q0 | a date is set |

### Track 2: data, live and history (P0 / P1)
| # | Step | Class | Done when |
|---|---|---|---|
| 2.1 | **Stale-aircraft fix in `score_eta`.** Today it scores each aircraft's latest report within 20 minutes of the newest position; on 12-15 that put positions 14 minutes apart in one run and kept a plane that had dropped off the feed (`N8139H`). Measured read-only: a 1 to 5 minute window gave 64 aircraft with 0.0 min spread, against 66 with 14.0 min at 20. Change the default (or drop aircraft whose last report is older than N minutes), with tests and a recorded effect on the briefing and App counts | Q1 to verify | a run shows one instant; the change is logged as a scoring-semantics decision |
| 2.2 | **Collection windows.** Re-enable collection in short, planned windows (for example one or two a week, 12:00 to 23:00 UTC when traffic is busy): poller, pipeline, gold serving, scoring, briefing, run in sequence (the demo refresh job already chains them, about 8 min). Purpose: real scored predictions (the live coverage check needs n >= 200), accumulating forecast runs (M3 Gate C needs 7 days), and a live demo | Q2 per window | window one done and read back; the budget per window is known |
| 2.3 | **Monthly backfill (DATA-3)**, off-platform: new monthly files toward at least 60 days of arrivals | Q0 on platform, S per month | each new month passes `gold_day_quality` |
| 2.4 | **Data checks as tests**: whole-second timestamps (the smoothing assumption), one-instant runs, cadence by day, replay label | Q1 | checks run in the refresh and fail loudly |
| 2.5 | `gold_day_quality` refreshed by the gold build and read by the opt-in filter | Q1 | table matches gold after each build |

### Track 3: Model 1 accuracy and uncertainty (P1)
| # | Step | Class | Done when |
|---|---|---|---|
| 3.1 | **Filtered retrain through the gate** (started 2026-12-30; result pending). Note: the challenger trains on days loaded after v9 was built, so it differs from v9 by more than the thin-day filter. Run a **control** retrain with `day_filter=all` on the same data so the effect of the filter can be read | Q2 each | both candidates in `promotion_audit`, each PASS or HOLD, with the confound written down |
| 3.2 | **Smoothing experiment** (frozen spec `m1_smoothing`, 9 fits). On a pass: the live path and a second gate on 15 s data before any promotion | Q2 | result written against the frozen rule, a miss included |
| 3.3 | **Range upkeep.** The width belongs to one model version. Rule: a version gets no range until its width row exists; recalibrate on a new champion; the live and replay coverage checks watch the 70 % floor | Q1 | a new champion cannot be promoted without a width |
| 3.4 | **Weather features live path** only if an offline gain clears its bar on production data (it was +2.1 % against a bar, so parked) | later | trigger: a new offline result |
| 3.5 | Kalman smoother, Transformer retry at 60+ days | P3 | trigger: smoothing helps / enough days |

### Track 4: the warning (M3) (P1)
| # | Step | Class | Done when |
|---|---|---|---|
| 4.1 | **Gate B:** a replayed overload written to a separate **test table** (never into `demand_forecast`), the alert SQL (parameter style unverified), one real email, and a quiet replay that sends nothing | Q1 | email arrived; message count matches the replay in the tests |
| 4.2 | **Forecast-run history**: make sure every scoring run appends to `demand_forecast` and the actual bin counts are recoverable, so judging has data | Q1 | at least 7 days of runs with actuals (collection windows feed this) |
| 4.3 | **Gate C (report only):** precision, recall, false alarms per day with n written next to them | Q0 on stored data | numbers recorded, or "insufficient data" |
| 4.4 | A **stale-forecast** row in the monitor, so a silent pipeline is visible | Q1 | row appears in `model_health` |
| 4.5 | The real AAR (open): until then the replay uses a lowered, labelled value | decision | a number with its source |

### Track 5: the Genie arrivals desk (M2) (P1)
| # | Step | Class | Done when |
|---|---|---|---|
| 5.1 | Apply the two v2 functions and run benchmark v2 once the workspace allows and you give the final go (pass bar approved 2026-12-29) | Q2, Genie allowance | result written, a miss included; v2 is not comparable with v1 |
| 5.2 | **Space as code (G6):** export a backup, then keep the definition in the repo | Q1 | backup file committed |
| 5.3 | CHAT-3: ground-check Genie answers when its trigger fires (`ask_genie` share of turns >= 20 %, not measured) | later | trigger measured |

### Track 6: chat and agent (P2)
| # | Step | Class | Done when |
|---|---|---|---|
| 6.1 | **Fix the `doc-05` / `doc-06` reliability** (the model skips `search_docs` about one time in three) as its own versioned prompt change with its own pre-registered gate | Q3 (golden runs) | three runs at the bar on valid data |
| 6.2 | Retry the range in the chat after 6.1, on a **single-snapshot run**, with a newly written bar | Q3 | bar met or a documented miss |
| 6.3 | Golden-set rule: data-dependent items run only on a one-instant dataset; run the set only on prompt, tool or loop changes (OPT-4) | Q0 | written in the plan |

### Track 7: the App (P1 / P2)
| # | Step | Class | Done when |
|---|---|---|---|
| 7.1 | Finish verifying part A: the caption under the map, the data-age label, the tiles, and that the chat answers unchanged | Q0 (your eyes) | you report each item |
| 7.2 | A small **model health** panel (coverage status from `model_health`, forecast age) and, later, the M3 warning state; replay label visible | Q1 | panel shows data or "insufficient data", never "OK" |
| 7.3 | Stay within 3 Apps; keep the staging App for checks | Q0 | none |

### Track 8: the experiment agent (M4) (P3, waits)
Steps 5 to 7 of `docs/AGENT_ML_PLAN.md` wait for the data scale-up and for the smoothing and filtered-retrain results to give it real proposals. Human approval of any promotion stays.

### Track 9: governance and repo hygiene (P0, ongoing)
| # | Step | Done when |
|---|---|---|
| 9.1 | **Branch consolidation.** Open branches: `feat/m1-range-ship`, `feat/m3-warning`, `feat/m2-genie-desk`, `feat/m2-benchmarks-v2`, `feat/gold-usable-days`, `feat/m1-smoothing`, `feat/m1-smoothing-impl`, `docs/predict-and-warn-article`, `feat/m1-checks`, `ci/auth-health`. Propose a merge order by dependency; open PRs only when you ask | an agreed order |
| 9.2 | CI: the existing checks, the weekly auth-health check, staging deploy; keep test and mutation counts in each plan | CI green on each merged branch |
| 9.3 | Update `MODEL_CARDS.md` (range and width), `RUNBOOKS.md` (trigger hold, replay vs live, one-instant runs) and `CHANGELOG.md` | docs match the workspace |
| 9.4 | A release (v1.2.0) when the range, the day-quality table and the warning gate are merged and deployed | tag cut |

### Track 10: content
One post per milestone, under the article rules (build on Databricks, say what failed, label replays, no endorsement claim, no person named): **M0** the range and the FDE advice (draft exists, fill-ins applied; publish after the merges and a screenshot); **M2** "predicts, Genie explains, benchmarks keep it honest"; **M3** "now it warns me"; **M4** the experiment agent. The demo video is refreshed at the end of each arc.

## 5. Sequence

**Now to +3 days (mostly Q0 and Q1)**
1. Read the filtered retrain and the gate; run the control retrain (3.1).
2. Finish verifying part A (7.1); M0 post ready (publish after 9.1 and a screenshot).
3. M3 Gate B (4.1) with a lowered, labelled AAR.
4. Branch merge order agreed (9.1); setup script proof (1.4); usage ledger started (1.1).

**+1 to 2 weeks**
5. Stale-aircraft fix (2.1) and collection window one (2.2).
6. Smoothing experiment (3.2). Genie v2 run (5.1) with your final go.
7. M2 post once 5.1 has a result.

**+3 to 6 weeks**
8. Weekly collection windows feed the live coverage check and M3 Gate C (4.2, 4.3); the monitor stale-forecast row (4.4).
9. Chat doc reliability (6.1), then the range in the chat (6.2). Health panel in the App (7.2). First monthly backfills (2.3).
10. M3 post when Gate B passes and Gate C has numbers or an honest "insufficient data".

**+2 to 3 months**
11. M4 agent steps 5 to 7 on real proposals; Transformer retry if at least 60 days; weather only if a new offline gain clears its bar; release v1.2.0 (9.4).

Each item ends with a written result, including a miss.

## 6. Risks and unknowns

| Risk | What we do |
|---|---|
| The trigger hold returns, and its cause is unknown | Log each refusal with the date; keep the offline lane busy; do not plan a schedule that needs triggers on a fixed day |
| No live data for a month, so live checks can't run | Collection windows (2.2); everything meanwhile is labelled replay |
| Small samples (8 held-out days, 3 check days, 4 scored rows) | State n next to every number; use report-only gates until n is large enough |
| The thin-day filter and smoothing both change what a model trains on | A control retrain (3.1) and the frozen smoothing rule; neither promotes on its own |
| The flaky chat doc items block unrelated chat changes | Fix them as their own change (6.1) |
| Free Edition policy or limits change | Re-read the limits page each quarter; keep the capability matrix current |
| Branch sprawl and conflicting copies of the same file | One merge order (9.1); each lane works only on its own branch |
| Token or GitHub App access lapses | Rotation reminder; check access at the start of each session |

## 7. Decisions needed from the user

1. **Collection windows (2.2):** how often, which hours, and the most compute you will spend per week.
2. **Stale-aircraft fix (2.1):** accept changing the scoring default (a scoring-semantics change) after a measured check.
3. **The real AAR (4.5):** a number and where it comes from, or keep replay-only.
4. **Merge order and PRs (9.1):** the order, and when I may open the PRs.
5. **Quota rule:** a daily or weekly cap on workspace runs that I treat as a hard limit.
6. **Priorities:** whether M3 (warning) or Genie v2 runs first when quota allows only one.

## 8. Decisions (2026-12-30, user)

1. **Run cap: 10 workspace job runs per rolling 7 days, counted from 2026-12-30 (not the calendar week).** It is a hard limit. Every run is logged in
   `docs/RUN_LEDGER.md` before it starts; at the cap I stop and say so, including at a refusal. (Before the cap was set, 2026-12-28 to 12-30 already had 11 runs started
   by me, 4 of them chat-tool apply and revert churn from the two golden sets; that churn is what the cap is meant to prevent.)
2. **Collection: one window a week, and track the quota to decide later.** The first window is not scheduled: it needs the stale-aircraft fix and a run-ledger slot.
3. **Stale-aircraft fix (2.1): verify, then change.** Measure the effect on the briefing and App counts with tests, record it as a scoring-semantics decision, then change the default.
4. **Priority when quota allows only one: left to me. My pick, in order: (1) M3 Gate B, (2) the smoothing experiment, (3) Genie v2.**
   Why: Gate B is the smallest (one short run and one email) and closes the "predict, then warn" story; it also unlocks the plumbing Gate C needs. The smoothing run is about
   9 fits on a frozen spec. Genie v2 comes last because it spends the Genie allowance, whose size is unverified, and a run in the ledger first tells us what a Genie run costs.
5. **AAR: replay-only for now** (decided earlier under M3 D1). No real AAR until you give one with its source.
6. **Branches: prepare a merge plan, no PRs.** Part B (the parked chat range) is moved out of the way before any merge, so the draft chat prompt cannot reach `main`; see `docs/MERGE_PLAN.md`.

### Result log
- **2026-12-30, step 3.1 (filtered retrain): gate PASS (dry run).** `train_eta` with `day_filter=usable` (38 usable days, test day 2026-09-01) registered challenger **v13**, test MAE **1.063** against
  the champion v9's 1.139 (+6.7 %, bar 2.0 %). `promote_eta` ran with `apply=false`: verdict PASS, audit row written, **`@champion` is still v9**. Caveats written next to the number: the challenger
  also trained on days loaded after v9 was built (so the thin-day filter is not the only difference), the gate is one held-out day, and **v13 has no stored range width**: a promotion without a
  width would make the App and briefing fall back to plain ETAs (plan rule 3.3), so a width calibration must come first. Next: the control retrain (`day_filter=all`) to separate the filter from the extra days.
- **2026-12-30, step 3.1 control: the thin-day filter shows no measurable effect.** Control retrain `day_filter=all` (run 391829146943226, 10:02 to 10:35 UTC) registered **v14**, test MAE **1.061**;
  the filtered v13 had 1.063 (difference 0.002 min, 0.2 %). Gate dry run for v14 (10:36 UTC, `apply=false`): **PASS**, 1.061 vs champion v9 1.139 (+6.9 %); audit row written; **`@champion` still v9**.
  Reading: the roughly 7 % gain over v9 comes from retraining on the current, larger data, **not** from dropping the 6 thin days. Same limits as before: one held-out day, one seed per fit.
  Consequences: the filter stays opt-in with default `all` (no evidence to switch it on); a **promotion of a retrained model needs its own decision**, and **neither v13 nor v14 has a range width**. The usual way
  to get one (calibrate on days the model never saw) has too few days here: v14 was trained on every day before 2026-09-01, so only the test day and the three later days (2026-10-01, 11-01, 12-01) are unseen.
  A calibration design for that is a decision, not yet made.

