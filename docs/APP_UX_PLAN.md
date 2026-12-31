# SkyWatch: App UX pass for demos and interviews (built locally, NOT deployed)

Written 2026-12-31. Decisions (user, 2026-12-31): the App is mainly for **demos and interviews**; do **all four fixes**; **ask box at the top**.
The review that led here is the list of seven points in the conversation; the evidence is the screenshots of the App's real code run locally on live workspace data.

## What changed (`app/dashboard.py`, `app/data.py`, new pure helpers in `src/lib/app_view.py`, copied to `app/lib/`)

| # | Change | Why |
|---|---|---|
| 1 | **Stale / replay banner** under the header when the data is older than 2 h (the header dot's existing red threshold), and a note inside the ops briefing that it describes the stored picture | The briefing said "operating normally" on 20-hour-old replay data; only a small pill said otherwise |
| 2 | **KPI tiles use captions, not text deltas** ("capacity 270", "at 08:30 UTC", "none") | A text delta draws an up arrow in this Streamlit version, which reads as "it went up" |
| 3 | **Reload button + tooltip** ("↻ Reload": reloads the stored picture; new data needs Get SkyWatch ready) and the contradictory "refresh it from the chat page sidebar" note removed | The note and the button said different things |
| 4 | **"Show arrivals as a table" expander** under the map: 15 soonest arrivals with the same range text as the tooltip | The range was only visible by hovering, so not on a phone, in a screenshot, or for a reviewer without the map |
| 5 | **Model health expander**: the latest overall range check rows from `model_health` (replay labelled "not live traffic", insufficient data shown as such, never as OK), and a line that the M3 warning is not switched on | Trust signal for the range; room for the warning later |
| 6 | **Ask box at the top** (text input plus the three starter questions) that opens the chat with the question; the old bottom block is gone; the page-hash fix is applied again right before the new input | Chat is the headline feature and was below the fold |
| 7 | Title is a header, so it stays on one line | It wrapped onto two lines at 1400 px |

## Verification
- Unit tests for the pure helpers (13 cases; 16 deliberate breakages, 15 caught at once and 1, the replay suffix, now has a test) and 8 text-pins for the dashboard wiring (the page cannot run in unit tests). Suite 407 passed, `ruff` clean.
- **Seen:** the page run locally (App's own code, live workspace data) with Playwright, before and after.
- **Not seen:** the **map** (this sandbox cannot load Streamlit's map-token host, so the panel shows an error here; the deployed App shows it), the **deployed App** (needs a workspace login), the chat page after asking a question (not asked, to save model tokens), and the page on a phone.

## Needs a decision or a grant before it is deployed
- **Deploy** is a workspace change: the App restarts and then stops itself after about 24 hours.
- **The health panel will say "not readable by this App yet"** until the App's service principal has `SELECT` on `skywatch.ml.model_health` (a grant in the SQL editor). Locally it read the table because it ran as the user.
- The explicit run ledger (cap 10 per 7 days) does not count an App deploy as a job run; I will log it anyway.

## Open points, not changed
- The caption under the map still says "About 8 in 10 landings fall inside it" while the measured values are 77.7 % (v9, 3 check days). It could quote the measured number.
- The demand chart is nearly flat at AAR 90 on replay data; that is the data, not the layout.
- The "Alerts" tile and the future M3 warning have no shared place yet; the health panel line is a placeholder for it.

## Theme prototype (Tier 1), 2026-12-31: built and tested locally, NOT deployed
Branch `feat/app-theme` (cut from `feat/app-ux`). Decision: the user asked to prototype the theme; this is a prototype for review, not a change to the live App.
- **`app/.streamlit/config.toml`:** a light theme: primary `#1559C7`, background `#F6F8FB`, secondary background `#E8EEF6`, text `#14213D`, sans-serif font. Local colours only.
- **`app/style.py`:** one small stylesheet applied once from `app.py` for every page: a system font stack (no web font, no image, no URL), KPI cards, rounded banners, expanders and buttons, a hover accent on the starter questions.
- **KPI tiles are now cards** (`app_view.kpi_html`, everything escaped) with the sub line inside the card; chart colours come from the theme (`style.ACCENT`, `style.CAPACITY`).
- **Tests:** `tests/test_app_theme.py` pins: only keys this Streamlit version knows; valid hex colours; text and accent contrast (body text at least 7:1, accent and white-on-accent at least 4.5:1, status text at least 4.5:1); no external resource in the CSS; the accent equals the theme's primary colour; the stylesheet applied once from the entry point; equal minimum card height; no background on Streamlit's generic block wrapper.
  15 deliberate breakages, all caught (two were found by looking at the render: uneven card heights, and white boxes behind every section; both fixed and pinned). Suite 419, `ruff` clean.
- **Seen:** the dashboard (top and bottom, both expanders open) and the chat page, rendered locally on live workspace data with Playwright.
- **Not seen / unverified:**
  - the **deployed** App (needs a login) and the **map** (this sandbox cannot load its tiles);
  - whether the deploy copies the hidden `.streamlit` folder, so that Streamlit reads the theme there (a runtime check is `st.get_option("theme.primaryColor")`);
  - the CSS selectors were checked against Streamlit 1.38 only: a different version may stop them applying (nothing breaks, the page just looks plainer);
  - a **dark** theme, a phone view, and printing are not covered.
- **To ship:** a deploy of the App (restart, then it stops itself after about 24 hours), after the same UX-pass decisions (health read access). The branch order is `feat/app-ux` first, then `feat/app-theme`.
