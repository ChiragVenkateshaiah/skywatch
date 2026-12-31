# SkyWatch App redesign: a production-style manager console and chat (staged; stage 1 built locally, NOT deployed)

Written 2026-12-31. Decisions (user): **separate pages**, **light enterprise** look; ML outputs: **model card and gate history, range and coverage, forecast quantiles**;
chat upgrades: **conversation history, citations as chips, feedback and export**. Builds on `feat/app-ux` and `feat/app-theme`.

## Stages
| Stage | What | State |
|---|---|---|
| **1** | Shared header with status chips, the stored-picture banner, "what to watch", and three manager pages: **Overview**, **Arrivals**, **Forecast and capacity** (a what-if AAR, per-bin risk, the quantile band against capacity) | **Built, tested, viewed locally** |
| 2 | **Model performance** page: model card (version, test MAE against the baseline), promotion history, range widths and coverage (replay labelled) | **Built, tested, viewed locally; the model-card job NOT run, table not created** |
| 3 | **Chat**: conversation history (this visit), source chips, transcript export, feedback kept | **Built, tested, viewed locally with seeded turns; no real question asked** |

## Stage 1: what changed
- **Navigation** (`app/app.py`): sections Manager (Overview, Arrivals, Forecast and capacity) and Assistant (Chat with SkyWatch). `dashboard.py` became `overview.py`; no stale copy remains.
- **`app/common.py`:** shared constants, cached loaders, the page header (title, subtitle, chips: data age, as-of time, Model 1 version, assumed AAR; Reload; the stored-picture banner) and the map.
- **Overview:** ask box and starter questions, four KPI cards, **What to watch** (data state, next landing with its range, capacity over the forecast, rule flags), the ops briefing, the next 6 arrivals, the demand chart, links to the detail pages, and the model-health expander.
- **Arrivals:** filters (landing within N minutes, aircraft types), three cards, the map, the full table with the range text, CSV download.
- **Forecast and capacity:** a what-if AAR (never stored), four cards (capacity per bin, peak, bins over, bins at risk), the chart with its q10 to q90 band, a bin-by-bin table with risk labels, and an explanation that SkyWatch has no gate or crew data.
- **Pure helpers** (`src/lib/app_view.py`, copied to `app/lib/`): chips, header, section heading, `bin_risk` (the same rule as the Genie capacity function), `forecast_table`, `watch_items`, `watch_html`.
- **Look:** chips, header, section and watch-list styles; an opt-in white card marker; everything local (no web font, image or URL).

## Checks
- 24 new pure tests plus page-structure pins; mutation checks on the helpers: 22 breakages, 20 caught at once, 2 real survivors fixed with tests (a "delayed" picture counted as stored; the next landing taken from the first row), 1 equivalent mutant.
- **A local smoke run found a bug the text tests could not:** `st.pydeck_chart(height=...)` is not accepted in Streamlit 1.38 and crashed the Arrivals page. Fixed and pinned. The lesson is written down: **run every page locally before any deploy.**
- Suite 441 passed, `ruff` clean.
- **Seen:** all three pages on live workspace data, in a local browser. **Not seen:** the deployed App, the map (this sandbox cannot load its tiles), a phone, the Chat page after this change (unchanged apart from the theme).

## Unverified until a deploy
- The default page's hash fix (`align_page_hash("overview")`): the entry page's url path is assumed to be its file name, as it was for `dashboard`. The first deploy must repeat the fresh-start check (type a question on the Overview ask box).
- That the theme folder and the new modules are copied by the deploy (`.streamlit/config.toml`, `common.py`, `style.py`).
- Page names are new: any bookmarked old URL goes to the default page.

## Stage 2 and 3: what they need
- **Model card:** the App cannot read the model registry (no EXECUTE on models on this metastore). A tiny job would **publish a model card row** (version, tags, test MAE, baseline, gate verdict, written when a gate runs) to `skywatch.ml.model_card`; the page reads that table. New table, one job.
- **Grants:** `SELECT` on `skywatch.ml.model_health`, `promotion_audit`, `eta_interval`, `model_card` for the App's service principal.
- **Chat history:** needs a conversation id and the user's identity on each `chat_audit` row (a column and a reader), or session-only history if that is too heavy.
- **Not collected yet:** drift (the monitor is paused) and scored predictions (4 rows): those panels will say so, never show a made-up value.

## Stage 2 result (2026-12-31)
- **Page** `app/performance.py`: model-card cards (champion and challenger, test error, baseline, percent lower), promotion history (newest first, verdict and short reason), range widths with check coverage, a "does the live model have a width" status, recent coverage checks (replay labelled), and a "what is not shown" note. Any unreadable table says so.
- **Publishing:** `src/lib/model_card.py` (pure), notebook `src/publish_model_card.py` and job `skywatch-publish-model-card` (on demand, print-only by default; `write=true` replaces `skywatch.ml.model_card`). **Not run**: it would be a workspace job run, so it needs a go-ahead and a ledger entry (run #5 would be the next).
- **Seen locally on live data:** promotion history (5 real decisions), the v9 range row (2.277, target 80 %, check 77.7 %). The model-card section shows "not readable" because the table does not exist yet. That is the honest state until the job runs.
- **Bug found by looking:** the predictions query never selected `model_version`, so the header chip and the live-version check were silently empty on every page. Fixed and pinned.
- **Tests:** 460 pass, `ruff` clean; 13 mutation checks on the new helpers, 11 caught, 1 survivor (range-table order) fixed, 1 equivalent.
- **Unverified:** a direct deep link to `/performance` on a cold-started local server showed a "Page not found" dialog once, while clicking through the sidebar did not. It may be a cold-start quirk of Streamlit 1.38; check on the first deploy. The deployed App also needs `SELECT` on `model_card`, `promotion_audit`, `eta_interval` and `model_health`.

## Stage 3 result (2026-12-31)
- **Source chips** under every answer: one per tool or source used (live snapshot, Genie, docs, model explanation, data tool); a failed call shows as a red "Failed" chip even if the same tool worked earlier.
- **Conversation history:** "New conversation" archives the current one; earlier ones are listed in the sidebar and reopen without losing the current one (up to 12). **For this visit only**, and the sidebar says so. Saving history across visits needs a conversation id and the user identity on each `chat_audit` row (a schema change): **not done, a separate decision**.
- **Export:** a Markdown transcript (questions, answers, sources, data age, checked or not). It contains no turn ids and no endpoint names.
- **Feedback:** the existing 👍/👎 to the audit log is unchanged; no new workspace writes (a test pins that `chat.py` still has exactly two writes).
- **Header:** the chat page now uses the same header and chip style as the other pages.
- **Tests:** 477 pass, `ruff` clean; 12 mutation checks on the new helpers, all caught.
- **Seen locally:** the page rendered with two hand-made turns (one checked, one fallback with a failed tool) and one past conversation. **Not seen:** a real answer (that calls the model endpoint and the warehouse, so it needs a go-ahead), the export file opened, history swapping by click, and the deployed App.
- **Look-and-feel slip caught while checking:** my first render looked unstyled only because my test harness skipped the entry point that applies the stylesheet; the real App applies it in `app.py`.
