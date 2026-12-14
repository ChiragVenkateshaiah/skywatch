# SkyWatch — daily log

The chain of working-day checkpoints, written by `/start-day` and `/end-day`
(`.claude/commands/`). Append only. Each entry starts with a machine-readable marker; there must be
no gap: every START follows an END, and anything done between them is recorded in the next START.

<!-- checkpoint type=END ts=2026-10-19T17:46Z -->
## 2026-10-19 · END · 17:46 UTC

- **Since:** first entry of the log — no START recorded. Previous checkpoint:
  `docs/CAPABILITIES_ROADMAP.md` §8 ("Where we stopped").
- **Done (merged to `main`):**
  - #45 pre-interview refresh job (DATA-1) — READY in 8.5 min; parallel serverless starts waited
    645–705 s, so tasks run in sequence
  - #46 "Arrivals seen today" relabel
  - #44 capabilities roadmap
  - #47 local ops agent `scripts/demo_ready.py` (DATA-2a) — the agent once invented an error;
    evidence-in-prompt + quote check fixed it
  - #48 Chat with SkyWatch (CHAT-1, App v2.0) — 9 UC tool functions, grounding loop, golden set
    38/37/38 of 38, SP self-check 14/14, Get SkyWatch ready, demo warm-up + `docs/DEMO_SCRIPT.md`
  - #49 live snapshot (OPT-1) — chat p50 5.2 s → 2.1–2.6 s at 38/38; `docs/LESSONS.md` (DOC-1)
  - #50 Streamlit pinned to the App's 1.38.0 — fixed the chat page crash (`width=` TypeError)
- **In progress:**
  - `app/minimal-dashboard` (APP-1) — pushed, **not merged, not deployed**: the one-screen
    dashboard (freshness pill, 4 KPIs, briefing card, one map with alert rings, one chart, "Ask
    SkyWatch" buttons → chat). Tested headless on Streamlit 1.38.0; the dashboard → chat hand-over
    reached the chat but failed on the warehouse, so it is still unverified.
  - `chore/day-commands` — `/start-day` and `/end-day` (this log). PR to be opened.
- **Decisions:** keep history and reset only the live picture before interviews; recorded demo;
  Maverick primary / Llama 3.3 70B fallback; three-run ≥ 90% ship rule; refresh is a human action
  (the model only reads `refresh_status`); minimal dashboard keeps the map and drops
  click-to-predict.
- **Blockers / risks:** the SQL warehouse won't start — "Cannot create the resource, please try
  again later" (user: Free Edition quota). The App's compute is now STOPPED too. Golden-set runs
  were the biggest compute cost today (~15 runs) → roadmap OPT-4.
- **Live state:** App UNAVAILABLE / compute STOPPED; warehouse STOPPED (won't start); schedules
  PAUSED; CLI auth OK.
- **Next:**
  1. Check the warehouse state read-only (`databricks warehouses get 8fd481cbf45ac93e`); only if
     it can run, one `SELECT 1`. Start the App (`bundle run skywatch_arrival_manager`) once it does.
  2. Branch `app/minimal-dashboard`: re-run the hand-over test (chat page with `pending_question`
     preset → one checked turn; test with Streamlit 1.38.0, `PYTHONPATH=app`).
  3. Deploy; `apps logs … | grep SELFCHECK` (expect 14/14); open the App once in a browser —
     dashboard, one Ask button, the chat answer. Then open + merge the APP-1 PR.
  4. Merge the `chore/day-commands` PR if not done.
  5. OPT-4 (quota-aware evaluation) before any further golden-set run; then CHAT-2.

<!-- checkpoint type=START ts=2026-10-21T06:09Z -->
## 2026-10-21 · START · 06:09 UTC

- **Previous checkpoint:** 2026-10-19 END 17:46 UTC ✓
- **Between days:** #51 `chore/day-commands` (`/start-day`, `/end-day`) merged to `main` at
  2026-10-19 17:49 UTC. No other commits or PRs since.
- **State:** branch `main`, in sync with origin; no uncommitted changes; no open PRs;
  `app/minimal-dashboard` has 1 unmerged commit (pushed, no PR); CLI auth OK; warehouse STOPPED;
  App UNAVAILABLE / compute STOPPED; last refresh (`skywatch-demo-refresh`) SUCCESS, started
  2026-10-19 14:52 UTC.
- **Blockers carried over:** the SQL warehouse would not start on 2026-10-19 (Free Edition quota)
  — not re-tested yet; the App depends on it. Golden-set runs need OPT-4 first.
- **Plan for today:**
  1. Check the warehouse state read-only; only if it can run, one `SELECT 1`. Start the App
     (`bundle run skywatch_arrival_manager`) once it does.
  2. Branch `app/minimal-dashboard`: re-run the hand-over test (chat page with
     `pending_question` preset → one checked turn; Streamlit 1.38.0, `PYTHONPATH=app`).
  3. Deploy; `apps logs … | grep SELFCHECK` (expect 14/14); open the App once in a browser —
     dashboard, one Ask button, the chat answer. Then open + merge the APP-1 PR.
  4. ~~Merge the `chore/day-commands` PR~~ — done (#51).
  5. OPT-4 (quota-aware evaluation) before any further golden-set run; then CHAT-2.

<!-- checkpoint type=END ts=2026-10-21T09:12Z -->
## 2026-10-21 · END · 09:12 UTC

- **Since:** START 06:09 UTC
- **Done (merged to `main`):**
  - #52 minimal one-screen dashboard with Ask SkyWatch hand-over (APP-1, App v2.2)
  - #53 quota-aware golden-set eval (OPT-4) — skips unchanged full runs (`--force`), caches tool
    results per data version (`--fresh-tools`), prints tool SQL / cache hits / model calls
  - #54 `search_docs` — the chat answers how/why from the docs, cited and checked (CHAT-2)
  - #55 roadmap: CHAT-2 marked done
- **From the session (not in git):**
  - Warehouse started again (user ran `warehouses start`; RUNNING, `SELECT 1` ok) — the
    2026-10-19 quota blocker is gone. App restarted (user ran `bundle run`).
  - APP-1 hand-over test passed in two halves (Streamlit 1.38.0); deployed 06:30, SELFCHECK
    14/14; user checked dashboard → Ask → chat answer in a browser.
  - OPT-4 live check, one item twice: tool SQL 7 → 1 on frozen data.
  - CHAT-2: index built with `scripts/index_docs.py` — 207 passages in `skywatch.chat.doc_chunks`.
    Hit the embedding QPS limit (batch 16 → REQUEST_LIMIT_EXCEEDED) → batches of 4 + pause.
    A 256-word passage measured 550 tokens (gte reads 512) → a 1,500-char cap per passage.
    `GRANT SELECT ON TABLE skywatch.chat.doc_chunks` to the App SP. Prompt `chat-v2.2.1`.
  - Golden set 44 items, three runs: 43/44 (44/44 rescored), 43/44, 42/44 — ship rule met; the
    38 CHAT-1 items 38/38 in all three; ~210 model calls, 9 tool SQL calls (cache).
  - Deployed 08:01 from `chat/knowledge`: SELFCHECK 15/15 (new `docs` line: 207 passages).
    User checked "How does Model 1 predict landing times?" in a browser — cited
    `[ML_ROADMAP.md §Model 1 — Time-to-touchdown (ETA)]`.
- **In progress:** nothing. No branch with commits outside `main`; no open PRs; `main` clean.
  Uncommitted: none.
- **Decisions:**
  - CHAT-2 index: a local script → Delta, not a bundle job (the bundle doesn't sync `*.md`;
    serverless job starts waited ~11 min).
  - CHAT-2 corpus: README + 12 docs; without `DEMO_SCRIPT.md` and `SKYWATCH_MLOPS_ARTICLE.md`.
  - Golden items doc-02 / doc-03 / doc-05 widened where the answers were right (doc-05 had
    required a key name the grounding check forbids).
- **Blockers / risks:**
  - Data is still as of 2026-10-19 15:01 UTC (last refresh SUCCESS 2026-10-19 14:52) — run the
    refresh before any demo.
  - The App's compute is still ACTIVE (it uses quota while it runs).
  - doc-05 / doc-06 are flaky: the model sometimes skips search_docs or doesn't cite — the guard
    then falls back to the tool rows.
  - `index_docs.py` must be re-run after a doc change in the corpus, then the App restarted.
- **Live state:** App RUNNING / compute ACTIVE (deployment `01f1cd25b5e5`, 08:02 UTC);
  warehouse STOPPED (auto-stop); refresh job has no schedule (other schedules not re-checked
  today — PAUSED on 2026-10-19); CLI auth OK (token expiry 10:13 UTC, refreshes on use).
- **Next:**
  1. Decide whether to stop the App's compute to save quota until the next demo
     (`databricks apps stop skywatch-arrival-manager --profile skywatch`).
  2. Before a demo: run the refresh (App → *Get SkyWatch ready*, or `scripts/demo_ready.py`),
     then check the freshness pill.
  3. Pick the next roadmap item: CHAT-3 (Genie v2) waits for its trigger (`ask_genie` share
     ≥ 20% or 👎 rate ≥ 2×); else OPT-2 or the doc-05 / doc-06 tool-choice weakness.
  4. Golden-set runs only after a prompt / tool / loop change; OPT-4 skips the rest.

<!-- checkpoint type=START ts=2026-10-22T05:02Z -->
## 2026-10-22 · START · 05:02 UTC

- **Previous checkpoint:** 2026-10-21 END 09:12 UTC ✓
- **Between days:**
  - App stopped by the user at 2026-10-21 09:39 UTC (`databricks apps stop`) — the END entry
    still said RUNNING / ACTIVE.
  - OPT-2 built on `opt/tracing` (`e5cfe32`): one MLflow trace per chat turn (App, tagged with
    the `chat_audit` turn_id) and per refresh run (`demo_ready.py`, real timestamps, no compute);
    bundle experiment `skywatch-traces` + App resource `traces-experiment` (CAN_EDIT). Live
    tests without warehouse / model compute into a probe experiment (deleted afterwards). Same
    PR fixed stale roadmap rows (DATA-1, CHAT-EVAL-1 done; CHAT-3 trigger not measured),
    re-ranked after CHAT-2 (no order change), §8 rewritten as the 2026-10-21 checkpoint.
  - #56 merged 2026-10-22 05:01 UTC.
- **State:** branch `main`, in sync with origin, clean; no open PRs; no unmerged feature
  branches; CLI auth OK; warehouse STOPPED; App UNAVAILABLE / compute STOPPED (still holds the
  CHAT-2 code — OPT-2 not deployed); last refresh SUCCESS 2026-10-19 14:52 UTC.
- **Blockers carried over:** data as of 2026-10-19 15:01 UTC; OPT-2 unverified in the App;
  doc-05 / doc-06 flaky (search_docs skipped or not cited).
- **Plan for today:**
  1. ~~Decide whether to stop the App's compute~~ — done (stopped 2026-10-21 09:39 UTC).
  2. Before a demo: run the refresh, then check the freshness pill.
  3. With the next App start: `bundle deploy` + `bundle run`, one chat turn, find its trace in
     `skywatch-traces` by `turn_id` (`docs/TRACING_PLAN.md` §4 step 4).
  4. Next roadmap item: CHAT-3 waits for its trigger (measure from `chat_audit`); else the
     doc-05 / doc-06 tool-choice weakness, using the new traces.
  5. Golden-set runs only after a prompt / tool / loop change; OPT-4 skips the rest.

<!-- checkpoint type=END ts=2026-10-22T05:23Z -->
## 2026-10-22 · END (reconstructed by /start-day) · 2026-11-22 17:47 UTC

*Reconstructed from git and GitHub only — no `/end-day` was run for this day.*

- **Since:** START 05:02 UTC
- **Done (commits on `fix/app-tracing`, not yet merged that day):**
  - `4e86796` fix: App tracing — pin mlflow-skinny, not mlflow-tracing; self-check trace line
  - `0a1893b` fix: start the tracing set-up when the chat page renders, not on the first question
- **In progress:** `fix/app-tracing` (merged later as #57 on 2026-10-23).
- **Decisions / session notes:** *unknown*
- **Live state:** *unknown* (App deploy / start, warehouse, refresh not visible in git).
- **Next:** carried over from the 2026-10-22 START plan.

<!-- checkpoint type=START ts=2026-11-22T17:47Z -->
## 2026-11-22 · START · 17:47 UTC

- **Previous checkpoint:** reconstructed END for 2026-10-22 added above (gap: no `/end-day`
  since the 2026-10-22 START).
- **Between days:**
  - 2026-10-23 09:55 `710a4f0` docs: App traces arrive without spans — the App cannot reach the
    storage host.
  - 2026-10-23 10:04 `1b85e8f` feat: eval turns as full MLflow traces (`--trace`); OPT-2 done with
    App traces as summaries.
  - #57 "OPT-2 done: App tracing fixes, eval turns as full traces" merged 2026-10-23 10:05 UTC.
  - 2026-10-24 05:33 `203d12f` fix: `search_docs` also searches the user's question (interleaved
    rankings, one embedding call); its span records the sources. Prompt `chat-v2.2.2`.
  - 2026-10-24 17:03 `525fdf1` docs: chat-v2.2.2 ship check — 43/44 on three full golden runs
    (doc-06 passed all three; doc-05 still fails, but not on retrieval).
  - #58 "fix: search_docs also searches the user's question (chat-v2.2.2)" opened — still OPEN.
  - Nothing from 2026-10-25 to 2026-11-22.
- **State:** branch `fix/docs-search-question`, in sync with origin, clean; `main` = origin/main
  (`372b5da`); unmerged branch: `fix/docs-search-question` (#58); open PRs: #58 (CI `test` pass,
  `validate` pass); CLI auth **EXPIRED** (refresh token invalid); warehouse *unknown* (needs
  auth); App *unknown* (needs auth; per #58 it was stopped and does not hold chat-v2.2.2);
  last refresh *unknown* (last known SUCCESS 2026-10-19 14:52 UTC).
- **Blockers carried over:** CLI auth expired; data last known as of 2026-10-19 15:01 UTC;
  App not redeployed since OPT-2 / chat-v2.2.2; doc-05 fails on tool choice / citation
  (needs a prompt or check change).
- **Plan for today:**
  1. Re-login: `databricks auth login --profile skywatch`, then re-check warehouse / App state.
  2. Merge #58 (user's call; CI green).
  3. Before a demo: run the refresh, then check the freshness pill.
  4. With the next App start: `bundle deploy` + `bundle run` (brings OPT-2 + chat-v2.2.2), one
     chat turn, check its trace summary in `skywatch-traces`.
  5. Next roadmap item: doc-05 — model skips `search_docs` or does not cite after the repair
     (prompt or check change); CHAT-3 still waits for its trigger (measure from `chat_audit`).
  6. Golden-set runs only after a prompt / tool / loop change; OPT-4 skips the rest.

<!-- checkpoint type=END ts=2026-12-09T07:16Z -->
## 2026-12-09 · END · 07:16 UTC

- **Since:** START 2026-11-22 17:47 UTC (no END was recorded after it; this entry covers 2026-12-04 to
  2026-12-09, one long working session — the log has no gap from here).
- **Done (merged PRs):** #58 search_docs also searches the question (chat-v2.2.2) · #59 launch README
  + headroom rounding (SMALL-1) · #60 doc-05 citation / key-name checks (chat-v2.2.3, live golden
  43/44) · #61 showcase video replaces the GIF · #62 architecture diagram · #63 roadmap re-rank
  (Arc 0 done) · #64 chat question vanished after Enter on a fresh App (Streamlit 1.38 page-hash
  widget id; `app/pagefix.py`) · #65 Arc 1 weather plan · #66 README says SkyWatch, not SkyWatch Lite
  · #67 weather step 0 (METAR script, mix) · #68 experiment 2 result · #69 ablation · #70 experiment 4
  + Arc 1 write-up. **Open:** #71 experiment framework (CI `test` + `validate` pass).
- **Done (from the session, not git):**
  - Deployed `chat-v2.2.3` to the App (2026-12-04); fix for the vanishing question verified on fresh
    live starts (0/4 with one call, 3/3 with two); user then stopped the App.
  - LinkedIn post: scheduled by the user (Monday).
  - Data: 3 ADS-B Exchange days (2026-10-01, 11-01, 12-01) downloaded off-platform, uploaded to the
    landing Volume, loaded in production (Bronze incremental, **Silver-only full refresh** because the
    15-min watermark dropped the older days, then Gold). Production `silver_metar` (791 rows, 27 days).
  - 40 adsb.lol days (20 fog + 20 clear, picked by seeded rule) converted off-platform
    (`scripts/adsblol_history.py`), loaded into the **separate** schema `skywatch.wxtest`.
  - Weather Arc 1, four experiments, pass rules written first: exp 1 unreliable (+15 % windy / -17.5 %
    fog); exp 2 CONFIRMED on adsb.lol (fog 18/20, +11.7 %; clear +13.4 %); exp 3 ablation: visibility +
    ceiling carry 90 %, era and season excluded; exp 4 on the production source NOT confirmed (18/27,
    +2.1 %, rule 19 / +2 %). **Champion unchanged; no live weather path.**
  - Framework: runner `src/run_experiment.py`, specs `experiments/*.yml`, `src/lib/experiments`; it
    reproduced exp 4 (54/54 scores identical) and exp 2 (80/80) exactly; old notebooks / jobs removed.
- **In progress:** branch `feat/experiment-runner` (+3 commits, pushed, PR #71, clean tree). Uncommitted:
  none. Not re-run with the runner: exp 3 (report only).
- **Decisions (user):** merge PRs in the order given; sky/wind ablation then production confirmation;
  checkpoint every fit, one fold per run, daily resume job (later superseded: schedules stay paused);
  keep the thin day 2024-03-27 (floor 3,000 rows); "Lite" bundle rename postponed; modularize as runner +
  specs in git; keep `wxtest` and the local data until the runner was proven (it now is).
- **Blockers / risks:** registered `skywatch.ml.eta_touchdown_wx` v1 (2-trial smoke) and v2
  `@challenger` — **must not be promoted** (needs a live weather feed; exp 4 says the gain is small);
  production tables hold no live data after 2026-11-30 (poller paused), so the App data is old; 2024
  adsb.lol coverage is thin; Free Edition quota is not visible through the API.
- **Live state:** App STOPPED (UNAVAILABLE); warehouse RUNNING (started by this session's queries,
  auto-stops ~10 min after the last one); 13 schedules, all PAUSED; 0 active runs; CLI access token
  expires 2026-12-09 07:59 UTC (refresh token status unknown — if a command fails, `databricks auth
  login --profile skywatch`); local data 4.4 GB under `/home/chirag/data` (`skywatch_adsblol`,
  `adsblol_hist`, `skywatch_backfill`).
- **Next:**
  1. Merge #71: `! gh pr merge 71 --merge` (CI green).
  2. Clean up (user to confirm): `DROP SCHEMA skywatch.wxtest CASCADE`; delete `~/data/adsblol_hist`
     and `~/data/skywatch_adsblol` (keep `skywatch_backfill` until the 3 days are final); optionally
     the unused `skywatch.ml.weather_*` tables after noting their results (they are in
     `docs/WEATHER_PLAN.md`).
  3. Plan Arc 2 (AGENT-ML): an agent that writes a spec in `experiments/`, a human approves, the runner
     runs it, the agent reads `ml.experiment_runs` (see `docs/EXPERIMENTS.md`). Write
     `docs/AGENT_ML_PLAN.md` first, rules before code.
  4. Other open items: doc-05 prompt rule (about 70 calls, optional); re-record dashboard/chat clips
     after `scripts/demo_ready.py` and between 12:00 and 23:00 UTC; "Lite" bundle rename (changes
     deployment state, own careful step); re-run exp 3 on the runner only if a reproduction is wanted.
  5. Before any App demo: refresh data (`scripts/demo_ready.py`), start the App, confirm the freshness
     pill; stop App and warehouse afterwards.

<!-- checkpoint type=START ts=2026-12-09T07:18Z -->
## 2026-12-09 · START · 07:18 UTC

- **Previous checkpoint:** 2026-12-09 END 07:16 UTC ✓ (chain intact, no gap)
- **Between days:** nothing (only the END log commit itself, 07:17 UTC)
- **State:** branch `feat/experiment-runner` (+3 vs main), in sync with origin, clean; open PRs: #71
  (CI `test` pass, `validate` pass); CLI auth OK; warehouse RUNNING; App STOPPED (UNAVAILABLE);
  last refresh not checked (13 schedules paused per last END).
- **Blockers carried over:** challenger `skywatch.ml.eta_touchdown_wx` v1/v2 must not be promoted;
  production data has nothing live after 2026-11-30 (poller paused); Free Edition quota not
  visible through the API.
- **Plan for today:**
  1. Merge #71: `! gh pr merge 71 --merge` (CI green).
  2. Clean up (user to confirm): `DROP SCHEMA skywatch.wxtest CASCADE`; delete `~/data/adsblol_hist`
     and `~/data/skywatch_adsblol`; optionally unused `skywatch.ml.weather_*` tables.
  3. Plan Arc 2 (AGENT-ML): write `docs/AGENT_ML_PLAN.md` first, rules before code.
  4. Other open items: doc-05 prompt rule (optional); re-record clips after `scripts/demo_ready.py`
     (12:00–23:00 UTC); "Lite" bundle rename; exp 3 re-run only if wanted.
  5. Before any App demo: refresh data, start App, check freshness pill; stop App and warehouse after.

<!-- checkpoint type=END ts=2026-12-14T09:48Z -->
## 2026-12-14 · END · 09:48 UTC

- **Since:** START 2026-12-09 07:18 UTC (no END was recorded for 12-09 to 12-13; this entry covers
  all of it, so the chain has no gap).
- **Done (git/GitHub):**
  - Merged: #71 experiment framework (12-09 07:18), #72 Arc 2 groundwork (12-10 04:50).
  - `feat/usable-day-gate` (PR #73, open, CI pass): `usable_day()` + 12 tests + `scripts/day_quality.py`,
    plus the DATA_SCALEUP_PLAN progress entries.
  - `feat/learning-curve` (PR #74, open, stacked on #73): learning-curve spec and result.
  - `feat/m1-uncertainty-plan` (PR #75, open, stacked on #74): intervals code, spec, job, result,
    the Monday article, and `docs/M1_RANGE_SHIP_PLAN.md` (design for review).
- **Done (from the session, not visible in git):**
  - Downloaded and uploaded 17 more ADS-B days (2023-06-01 plus 16 days): 23,040 + 1,440 files, 0 missing,
    1,440 files per day in the Volume. Bronze, Silver (full refresh) and Gold ran. 44 days loaded:
    38 usable, 6 thin (2025-09/11, 2026-01/03/05/06; 180 s cadence, 54-62 % confirmed).
  - Learning curve run (9 fits, 2 min 8 s): L10 1.3634, L20 1.3714, L30 1.3413 min; L30 vs L20 +2.30 %,
    6 of 8 days, CONFIRMED at the limit (one day carries it). Decision: no more downloads.
  - Intervals run (about 4 min): frozen rule ships N (prediction ± 2.0 min), pooled coverage 0.814;
    C 3.5 % narrower (not enough), Q wider. Coverage falls on the newest days (0.77, 0.71).
  - Article for Monday written, user scheduled it. Video `SkyWatch_data_arc.mp4` (1:43) recorded and
    checked by the user (in `C:\Users\chirag\Videos\`, not in the repo).
  - Read-only check 12-14: `predictions` has 2 rows, `predictions_scored` has 0, champion is v9.
- **In progress:** branch `feat/m1-uncertainty-plan`, pushed, clean; PRs #73, #74, #75 open and
  stacked (merge in that order, retarget each to `main` after the one below merges). #73 CI green;
  #74 and #75 show no CI because their base is not `main`. Uncommitted: nothing.
- **Decisions:** nested learning curve (L10/L20/L30, same 8 test days); 80 % coverage, cross-fit with
  30 train days and 5 day-folds, 4 bands, fallback N; no more downloads after the 16 days; `skywatch.wxtest`
  drop still declined; video made with the same tools as the first one.
- **Blockers / risks:**
  - Step 4 design waits for the user's answers D1-D4 (width for v9, wording, replay check, alert floor).
  - The ±2.0 min came from a 30-day-pool model, not champion v9 (must be calibrated for v9).
  - Live coverage cannot be measured: scoring is paused and `predictions_scored` is empty.
  - Coverage drifts down on the newest days (0.71 on 2026-11-01).
  - Side effects of the video work: an unsaved draft tab in the SQL Editor ("New Query 2026-12-13 08:51:31"),
    and a saved Chromium login profile under `/tmp/claude-1000/.../video/profile` (temporary).
- **Live state:** App STOPPED (UNAVAILABLE); warehouse STOPPED; schedules paused (as at the last END);
  CLI auth OK; last refresh not checked.
- **Next:**
  1. Merge #73, then retarget #74 to `main` and merge, then #75 (`! gh pr merge <n> --merge`; user's call).
  2. Answer D1-D4 in `docs/M1_RANGE_SHIP_PLAN.md`, then build step 1 (pure functions + tests, no Databricks change).
  3. `calibrate_interval.py` for champion v9 (check v9's creation time against the 16 new days first), then
     `score_eta.py` writes `eta_lo/eta_hi`, then App/briefing/chat tools, then the monitor coverage check.
  4. Wire `usable_day()` into `build_gold`; fix the monitor (expected-paused state, PSI without hour/day-of-week,
     the SQL Alert).
  5. Later: Arc 2 steps 5-7, ops-agent golden set, `system.billing` check, M2 seasons/trend and monitoring.
  6. Before any App demo: `scripts/demo_ready.py`, start the App, check the freshness pill; stop App and
     warehouse afterwards.
