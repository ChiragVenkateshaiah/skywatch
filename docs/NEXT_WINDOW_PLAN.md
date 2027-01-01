# Next run window (opens 2027-01-06 08:00 UTC, 10 runs): proposed sequence. PLAN ONLY. Each workspace step needs the user's go-ahead.

## Carried over (decided, waiting for a window)
- **Bands write** (decided to hold until reset, 2027-01-01): 4 rows for v9 in `eta_interval_band`, about 2 minutes. The rule is approved.
- **Freshness window 20 to 1 minute** (deployed in the job parameters on 2027-01-01; takes effect at the next `score_eta` run).
- **v14 promotion**: held at v9 (2026-12-31). Still open: shadow v14 first (Opus idea 17) or decide on the existing evidence.
- **Collection window** (4 hours, 19:00 to 23:00 UTC, 2 runs) and its 1-hour trial first (`docs/COLLECTION_WINDOW_PLAN.md`).
- **Still waiting on the user**, not on a window: the App review, the Genie v2 go-ahead, whether the reduced Gate B bar counts (no schedule until then), when to open PRs.

## Before the window (offline, no runs, can start now)
1. **App caption: PREPARED (2027-01-01), branch `feat/app-redesign-caption`, built and tested, not deployed.** `lib/range_text.caption_for(half_widths)` is **data-driven**: with one fixed margin it says so and adds that the range holds less well beyond about 15 minutes out (true today: the v9 constant covered about 63 to 69 % beyond 20 minutes); with margins that differ by distance it says the margin grows with distance, quotes the smallest and largest shown, and says it **aims at** 8 in 10 at every distance (checked on days the model had not seen), never that it is guaranteed. Because it follows the widths shown, it is true in either world and **can deploy before or after the bands**. Seen rendering in both worlds on live data (the bands one with simulated widths). Suite 493 on the branch.
2. **A check that the bands reach the App end to end on replay data** is covered by the print-only run; the first real proof is the `score_eta` run below.
3. Anything the user decides from the App review.
4. **The deploy tree**: one merge containing every deployed resource (`deploy/bands` is the latest; the caption branch is added to it).

## Proposed runs (about 9 of 10; the order matters)
| # | Step | Minutes (from the ledger) | Why this order |
|---|---|---|---|
| 1 | `skywatch_calibrate_crossfit` `model_alias=champion bands=true write=true bands_rule_approved=true` | about 2 | rows must exist before scoring can use them |
| 2 | deploy (not a run) with the caption, then `skywatch_score_eta` | a few | first run with the 1-minute window **and** the bands; read back `predictions`: one instant, ranges per band, `halfwidth_min` varying by row |
| 3 | `skywatch_replay_coverage` print-only (now measures the range actually shown) | about 3 | per-day coverage of what users see; compare with the 77.7 % of the constant |
| 4 | optional: `skywatch_replay_coverage write=true` | about 3 | records the replay rows in `model_health` (labelled REPLAY) |
| 5 | **1-hour collection trial** (`skywatch_collect_window --params poll_seconds=3600`) | about 60 | cost and errors of a long poller run before a 4-hour one |
| 6 | process the trial (`skywatch_window_process`, `window_start/window_end` of run 5, print-only first) | about 10 | first end-to-end test of the as-of build on real live data |
| 7 to 8 | the 4-hour window (`collect_window`, then `window_process`) if the trial passes | about 240 + 10 | the weekly window |
| 9 | optional: promotion of v14 after a decision, or a shadow comparison inside the window | 1 to 7 | only if the user decides |
| 10 | held back | | re-runs, a refusal, surprises |
**Minutes:** about 330 to 340 compute minutes if the 4-hour window runs, almost all in the poller. The ledger caps runs, not minutes; read the workspace usage after step 5 **before** step 7.

## Stop conditions and rules carried forward
- Log every run in `docs/RUN_LEDGER.md` **before** it starts, with its minutes afterwards; one workspace-touching action at a time; no retry loops on a refused trigger; stop at the cap and say so.
- A trial that shows the poller erroring, a quota hold, or a refusal stops the plan; the 4-hour window waits for the user.
- Claim a feature only after it ran; label replay as replay (the App still shows a December replay until live data is scored and processed).
- **Gate C and the bands check stay honest:** the as-of reconstruction is a replay on live data and must be labelled so; whether it counts for Gate C is decided in writing before the window (Opus idea 11).
