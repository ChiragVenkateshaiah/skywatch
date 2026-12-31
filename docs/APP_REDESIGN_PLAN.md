# SkyWatch App redesign: a production-style manager console and chat (staged; stage 1 built locally, NOT deployed)

Written 2026-12-31. Decisions (user): **separate pages**, **light enterprise** look; ML outputs: **model card and gate history, range and coverage, forecast quantiles**;
chat upgrades: **conversation history, citations as chips, feedback and export**. Builds on `feat/app-ux` and `feat/app-theme`.

## Stages
| Stage | What | State |
|---|---|---|
| **1** | Shared header with status chips, the stored-picture banner, "what to watch", and three manager pages: **Overview**, **Arrivals**, **Forecast and capacity** (a what-if AAR, per-bin risk, the quantile band against capacity) | **Built, tested, viewed locally** |
| 2 | **Model performance** page: model card (version, test MAE against the baseline, gate verdict), gate history, range width and coverage (replay labelled). Needs a small published table (below) and `SELECT` grants | Not started |
| 3 | **Chat**: conversation history, citations and tool calls as chips, feedback and export | Not started |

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
