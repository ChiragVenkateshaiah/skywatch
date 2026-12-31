# M1: check the ground (findings)

Milestone M1 of `docs/roadmap_fde.md` (on branch `feat/m1-range-ship`). Checked on 2026-12-23,
workspace `dbc-0fadb959-36a9`, Free Edition. Read-only unless stated.

| # | Question | Answer | Evidence |
|---|----------|--------|----------|
| D2 | Can usage be read from `system.billing.usage`? | **Yes** | `SELECT ... FROM system.billing.usage GROUP BY usage_date, sku_name` returned rows through 2026-12-23 (SQL, serverless, jobs, storage, real-time inference SKUs). |
| G0 | What does the existing Genie space contain? | **Tables only** | Space "SkyWatch — KATL Arrival Manager" (`01f1a7adfd07143d8c92fd72fa8fa48f`, created 2026-09-03, never updated). Its export has `version` and `data_sources` only. |
| B2 | Can an SQL Alert send an email on Free Edition? | **Yes** | Test alert (`SELECT 1`, email to the workspace user, every 5 min) via `databricks alerts-v2 create-alert`. It reached TRIGGERED at 2026-12-26 05:20 UTC and the user confirmed the mail arrived. The alert was deleted afterwards. |

## Genie space: what is there, what is missing

There: six tables, all in `skywatch.stream`: `gold_congestion`, `gold_holding`, `gold_kpis`,
`gold_touchdowns`, `gold_tracks`, `silver_positions`. Column format assistance and entity
matching are on.

Missing (the export has none of these keys):

- General instructions (what an arrival, ETA, ring or "inbound" means; time zone is UTC).
- Sample questions.
- Trusted SQL functions or example queries (roadmap G2).
- Benchmarks (roadmap G3).
- The prediction tables: `skywatch.ml.predictions`, `skywatch.ml.eta_interval`, the demand
  forecast. The space cannot answer "how sure is the model?" today.

Other spaces in the workspace (not SkyWatch): "SkyWatch Aviation Assistant" (June 2024 snapshot),
"NovaLake Gold Analytics", "Bakehouse Sales Starter Space".

## Not checked

- Size of the free monthly Genie allowance (not shown by the CLI).
- Whether `databricks genie genie-create-eval-run` (Beta) works here.
- Notification destinations beyond email.
