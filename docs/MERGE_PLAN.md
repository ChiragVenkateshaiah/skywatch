# SkyWatch: merge plan for the open branches (no PRs opened)

Written 2026-12-30 (user: "prepare a merge plan, no PRs"). `main` is at `11a7b03`. Nothing below is merged; this file is the order and the evidence.

## 1. The problem found

`feat/m1-range-ship` also carried **part B**, the parked range-in-chat work (draft prompt `chat-v2.3.0-draft`, range columns in `src/chat_tools.sql`, two extra golden items).
Lane E's and the smoothing branches were cut from it. Merged to `main` as is, the next App deploy from `main` would have shipped the parked prompt.
**Fix (done, no history rewritten):** one revert commit `5e0e1eb` on `feat/m1-range-ship`, and the old tip kept on branch **`parked/chat-range-part-b`** (`2dc0133`).
After the revert the shipped chat prompt is `chat-v2.2.3` and the golden set has 44 items.

## 2. Proposed merge order (each PR against `main`, one branch each)

| # | Branch | What it brings | Depends on |
|---|---|---|---|
| 1 | `feat/m1-range-ship` | the prediction range (scoring, App tooltip, briefing), coverage checks, replay coverage job, `CLAUDE.md`, FDE roadmap, the part B revert | none |
| 2 | `feat/m3-warning` | the M3 warning rule, replay inputs, draft alert SQL, decisions D1 to D5 | 1 |
| 3 | `feat/gold-usable-days` | `gold_day_quality`, its one-off job, the opt-in `day_filter` for `train_eta`, the thin-day plan | 1 |
| 4 | `feat/m1-smoothing-impl` (contains `feat/m1-smoothing`) | causal smoothing, the runner wiring, the frozen spec `experiments/m1_smoothing.yml` | 1 |
| 5 | `feat/m2-genie-desk` | the Genie desk functions, instructions, benchmark v1 and its three runs | none (older base `0f30202`) |
| 6 | `feat/m2-benchmarks-v2` | v2 functions, benchmark v2 (pass bar approved), `run_benchmarks.py` argument | 5 |
| 7 | `docs/predict-and-warn-article` | the M0 post draft (event name and repo link filled in) | publish after 1 and a screenshot |
| 8 | `feat/m1-checks` | the M1 findings (one doc) | none |
| 9 | `docs/next-phases-plan` | the next-phases plan, run ledger, this plan | none |
| 10 | `ci/auth-health` | the weekly auth-health workflow (one file); the other session's PR list suggests it is PR #79 (**unverified here**) | none |

Why this order: 1 first because the rest were cut from it; 2 to 4 are independent of each other; 5 and 6 are a separate line with their own base; the docs and CI branches carry no code risk.

## 3. Trial result (2026-12-30, throwaway branch, not pushed)

All ten branches were merged in that order onto `main` in a scratch worktree, running the full test suite after every code merge:

| After merging | Merge | Tests |
|---|---|---|
| 1 `feat/m1-range-ship` | clean | 385 passed |
| 2 `feat/m3-warning` | clean | 433 passed |
| 3 `feat/gold-usable-days` | clean | 471 passed |
| 4 `feat/m1-smoothing-impl` | clean | 500 passed |
| 5 `feat/m2-genie-desk` | clean | 512 passed |
| 6 `feat/m2-benchmarks-v2` | clean | 523 passed |
| 7 to 10 (docs and CI) | clean | not re-run (no code) |

At the end: `ruff` clean, `databricks bundle validate -t dev` OK, `PROMPT_VERSION = chat-v2.2.3` in both copies, no range columns in `src/chat_tools.sql`. The result differs from `main` by 69 files (about +5,100 and -26 lines).

## 4. Cautions

- The trial was one order on today's tips. If a lane pushes again, or a branch is merged out of order, re-run the trial; conflicts are most likely in the plan documents.
- The staging bundle's `validate` fails locally with or without these branches (it needs the CI service principal); CI is the check for it.
- Merging 3 and 4 changes `train_eta` and the experiment runner, but both are off by default: `day_filter` defaults to `all`, and the smoothing spec runs only when asked.
- Merging does not deploy anything. A deploy from `main` after step 4 would put the filter code and the new job definitions in the workspace; the workspace already has the one-off jobs from earlier deploys.
- No PRs are opened until you say so. Open them in the order above, one at a time, waiting for CI on each.


## Update 2026-12-31: six branches added, full trial merge clean (still no PRs; the user has not asked for any)
Branches added since the plan was written, in the order I would merge them (each against `main`, after its parent):
| # | Branch | What | After |
|---|---|---|---|
| 11 | `feat/range-width` | cross-fit range width (job, notebook, `lib/range_ship` helpers), promotion guard `require_range_for_apply` | 1 |
| 12 | `feat/m3-gate-b` | Gate B pieces and driver, the three fixes found on the first live calls, the Gate B result (MISS on the reminder) and the "drop the reminder" decision | 2 |
| 13 | `feat/fresh-aircraft` | `score_eta` freshness window 20 to 1 minute (notebook and both dev jobs), `docs/STALE_AIRCRAFT_PLAN.md` | 1 |
| 14 | `feat/app-ux` | the UX pass (stored-picture banner, tile captions, arrivals table, health panel, ask box) | 1 |
| 15 | `feat/app-theme` | the light theme and KPI cards | 14 |
| 16 | `feat/app-redesign` | Overview, Arrivals, Forecast and capacity, Model performance, Chat upgrades, the model-card job, the deploy plan | 15 |
Also: `feat/m1-smoothing-impl` now carries the smoothing result (not confirmed). `deploy/app-redesign` and `deploy/smoothing` are throwaway deploy branches, **not for merging**.
**Trial:** throwaway branch from `feat/m1-range-ship`, merging `feat/m3-warning`, `feat/gold-usable-days`, `feat/m1-smoothing-impl`, `feat/m2-genie-desk`, `feat/m2-benchmarks-v2`, `feat/range-width`, `feat/m3-gate-b`, `feat/fresh-aircraft`, `feat/app-redesign` (contains app-ux and app-theme), `docs/predict-and-warn-article`, `feat/m1-checks`, `docs/next-phases-plan`: **all 12 merges clean, no conflicts; 677 tests pass, `ruff` clean**, `bundle validate` OK.
**Deploy rule still applies:** deploy from a merge that contains every deployed resource. The workspace currently has the jobs from `feat/gold-usable-days`, `feat/range-width` and the model-card job, and `skywatch_experiment` baked with the smoothing spec.

Added 2026-12-31: row 17 `feat/window-asof` (after 13 `feat/fresh-aircraft`): the collection window build (as-of scorer, checks, notebook, two jobs). Full trial merge of all 13 branches: clean, 731 tests, `ruff` clean, `bundle validate` OK; deploy plan 3 to add, 3 to change, 0 to delete.

Added 2027-01-01: row 18 `feat/range-bands` (after 11 `feat/range-width`): range widths by predicted time, opt-in and inert until a band table exists. Full trial merge of all 14 branches: clean, 761 tests, `ruff` clean, `bundle validate` OK, deploy plan unchanged (3 to add, 3 to change, 0 to delete).

Added 2027-01-01: row 19 `feat/app-redesign-caption` (after 16 `feat/app-redesign`): the data-driven range caption. Full trial merge of all 15 branches: clean, tests pass, `ruff` clean, `bundle validate` OK.

Added 2027-01-02: row 20 `feat/stacked-demand` (after 12 `feat/m3-gate-b`): the stacked Model 2 v2 building blocks (pure library and tests only; nothing runs from it). Not yet trial-merged with the other branches.
