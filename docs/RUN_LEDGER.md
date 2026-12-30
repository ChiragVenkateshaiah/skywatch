# SkyWatch run ledger

Hard cap (user, 2026-12-30): **10 workspace job runs per rolling 7 days**, counted from 2026-12-30 08:00 UTC. A run is logged here **before** it starts.
Not counted: read-only SQL and REST calls, `bundle validate`, `bundle deploy`, and runs started by the user. Counted: every job run I start, print-only or not,
including a retry that is refused? No: a refused trigger starts nothing and costs nothing, but it is logged as a refusal.
At the cap I stop, say so, and wait for a decision.

## Before the cap (not counted, recorded for the record)
2026-12-28 to 2026-12-30 07:39 UTC: 11 runs started by me (replay coverage x2, ops briefing, chat setup x4, score_eta x1, gold day quality x2, filtered train_eta x1)
and 1 by the user (app keepalive). The filtered `train_eta` run (id 261160957228537, started 07:39 UTC) was approved before the cap and is still running; it is not charged.

## Window: 2026-12-30 08:00 UTC to 2027-01-06 08:00 UTC (cap 10)
| # | Time (UTC) | Job | Purpose | Result |
|---|---|---|---|---|
| | | | (the gate dry-run for the filtered retrain is next: `skywatch_promote_eta`, apply=false) | |
