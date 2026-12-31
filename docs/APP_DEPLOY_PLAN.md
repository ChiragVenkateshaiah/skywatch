# Deploy plan: the redesigned App (UX pass, theme, three stages), 2026-12-31 — PLAN ONLY, nothing deployed

Facts below were checked read-only on 2026-12-31 (`bundle validate`, `bundle plan`, `apps get`); nothing was changed on the workspace.

## What is being deployed
Pages Overview, Arrivals, Forecast and capacity, Model performance, Chat (`app/`), the theme and stylesheet, and one **new** job, `skywatch-publish-model-card`.
Branch stack: `feat/app-ux` → `feat/app-theme` → `feat/app-redesign` (each contains the one before).

## The hazard, confirmed (the deploy rule)
`bundle plan` from `feat/app-redesign` alone: **2 jobs deleted** (`skywatch_calibrate_crossfit`, `skywatch_gold_day_quality`), 2 changed (`promote_eta`, `retrain`), 1 added. Those two branches are not in the redesign stack.
So **deploy from a throwaway merge**: `feat/app-redesign` + `feat/gold-usable-days` + `feat/range-width` (named `deploy-trial2`, merged cleanly with no conflicts; 555 tests pass, `ruff` clean, `bundle validate` OK).
`bundle plan` from that merge: **1 to add (`skywatch_publish_model_card`), 0 to change, 0 to delete, 30 unchanged.** Never deploy from a plain feature branch.

## Current state of the App
Stopped (Free Edition auto-stop), no active deployment shown; its resources are the warehouse, chat endpoints, embedding endpoint, Genie space, the demo-refresh job and the traces experiment. The keep-alive job stays paused. After a start the App runs about 24 hours, then stops by itself.

## Steps (each needs your go-ahead; I stop after each and report)
| # | Step | Touches | Cost / ledger |
|---|---|---|---|
| 0 | Push the throwaway merge as `deploy/app-redesign` so the deploy is reproducible (a branch only, no PR) | repo | none |
| 1 | `databricks bundle deploy -t dev` from that merge: uploads the App source and creates the model-card job | workspace files and 1 job | no job run, not on the ledger |
| 2 | Run `skywatch-publish-model-card` once with `write=true`: creates `skywatch.ml.model_card` (2 small rows, from registry tags) | 1 job run, serverless, minutes | **ledger run #5 of 10**, logged before it starts |
| 3 | Grants for the App's service principal (name on the App's page; SQL editor as metastore admin, or I run them with your go-ahead if my access allows): `SELECT` on `skywatch.ml.model_card`, `model_health`, `promotion_audit`, `eta_interval` | permissions | none |
| 4 | `databricks bundle run skywatch_arrival_manager -t dev`: deploys the source and starts the App | App compute starts | uses daily compute, runs about 24 h |
| 5 | Verify (checklist below) | read only | none |

Grants go after step 2 because a grant on a table that does not exist yet fails. Table-level grants only: no schema-wide `SELECT` on `skywatch.ml`.
Step 2 can be skipped: the Model performance page then shows the model card as "not readable yet" and everything else works.

## Verification checklist (after step 4)
1. **Theme delivered:** sidebar is tinted, KPI tiles are cards. If the page looks plain, `app/.streamlit/config.toml` was not copied (stylesheet cards still show).
2. **Fresh-start question test:** on the freshly started App, type a question in the Overview ask box and send it; it must open Chat with the question asked (the Streamlit 1.38 page-hash workaround is assumed for the new first page).
3. **Direct link:** open `/performance` directly; the "Page not found" dialog seen once locally must not appear. If it does, note it; it does not block use.
4. Every page loads with no error box; the map shows tiles (it cannot be checked offline).
5. **Performance page:** promotion history shows 5+ real decisions; range table has the v9 row; model card shows champion v9 (after step 2) or "not readable" (if skipped).
6. **Overview:** stored-picture banner and chips agree with the data's age; "Model health" expander reads (or says it needs the grant).
7. **Chat:** one real question (a model-endpoint call and a warehouse query, a small spend) answers with source chips; export downloads; New conversation and reopen work; 👍 writes feedback.
8. Phone-width check of Overview (not done offline).

## Rollback
Everything is source files plus one new job. To go back: check out the previous deploy tree (the throwaway merge of `feat/gold-usable-days` + `feat/range-width` on `feat/m1-range-ship`), `bundle deploy -t dev`, `bundle run skywatch_arrival_manager -t dev`. The new job and table can stay (they change nothing else); the grants are harmless. No data is migrated or deleted by this deploy.

## Risks and what is unverified
- The deploy restarts the App; anyone using it loses their session.
- The theme folder delivery, the first-page workaround, the deep-link dialog, the map and phone view are unverified until step 5.
- A real chat answer has not been seen on the redesigned page (stage 3 was rendered with seeded turns).
- A bundle deploy never runs anything by itself, but it would make any scheduled job in the bundle active as defined (checked: the plan shows no schedule changes).
- Free Edition: the App consumes compute while running; stop it (or let it auto-stop) when the demo ends.

## Decisions for you
1. Run step 2 (ledger #5) or skip the model-card table for now?
2. Run the grants yourself in the SQL editor, or let me try (needs your go-ahead; I do not know if my access allows it)?
3. When: the deploy restarts the App and starts its 24-hour clock, so pick a time close to when it is needed.

## Progress log
- **2026-12-31, steps 0 and 1 done** (approved by the user). `deploy/app-redesign` pushed (`856cf42`, the three-branch merge plus the plan). `bundle deploy -t dev`: 208 files uploaded, 1 deleted; **1 job created (`skywatch-publish-model-card`), 0 changed, 0 deleted, 30 unchanged**; a plan afterwards shows 0 differences. No job was run (ledger still 4 of 10), the App is still **stopped** (the source is uploaded but the new pages are not live until step 4), no grants changed.
- **2026-12-31, step 2 done** (approved by the user; logged in the ledger before it started). `skywatch_publish_model_card` `write=true`: run 80454687048714, `SUCCESS` in 0.5 min, wrote 2 rows to `skywatch.ml.model_card` (champion v9 and challenger v14; read back by SQL). **Ledger: 5 of 10.** No model, alias or prediction table changed.
- **2026-12-31, step 3 done** (the user approved me running them). `GRANT SELECT` to the App's service principal on `skywatch.ml.model_card`, `model_health`, `promotion_audit`, `eta_interval`: all four statements `SUCCEEDED`; `SHOW GRANTS` confirms `SELECT` on `model_card`. Table-level only; no schema-wide grant. To undo: `REVOKE SELECT ON TABLE ... FROM <service principal>`.
- **2026-12-31, step 4 done** (user: "start the App and turn off once done"). `bundle run skywatch_arrival_manager`: deployment `SUCCEEDED`, app `RUNNING`, compute `ACTIVE`. The App answers at its URL and redirects to workspace login (HTTP 302). **Pages not seen by me:** the App needs a signed-in browser; a personal access token from this session is not accepted, so the checklist below must be done by the user (or the pages left unverified). The user allowed the App's host on this session's network so it could be reached; that setting can stay or be removed.
- Next: the user runs the checklist in a browser and reports; then the App is **stopped** (`databricks apps stop skywatch-arrival-manager`) as requested, or it stops itself about 24 hours after the start.
- **2026-12-31, App stopped** at the user's request ("stop the app, I will check later"): `databricks apps stop`, compute `STOPPED`. The deployed source stays; to look at it, start it again with `databricks bundle run skywatch_arrival_manager -t dev` (or the keep-alive job), then run the checklist. The App has therefore not been seen by anyone yet.
