# Changelog

All notable changes to SkyWatch are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows
[Semantic Versioning](https://semver.org/) — MAJOR for a new model or an architecture change
(e.g. the dev/staging split), MINOR for a new capability (a Track from `docs/MLOPS_PLAN.md`,
a new App panel), PATCH for fixes.

Project history before this file existed isn't itemized retroactively — `git log` and the
README's "Origins" section cover it. This changelog starts the discipline at 1.0.0, not before.

## [Unreleased]

### Added
- Experiment framework (`docs/EXPERIMENTS.md`): spec files `experiments/*.yml`, `src/lib/experiments`,
  one generic runner `src/run_experiment.py` + job `skywatch_experiment`, audit table
  `ml.experiment_runs`. Reproduces experiments 2 and 4 exactly; replaces three duplicated notebooks.
- Arc 1 weather experiments (`docs/WEATHER_PLAN.md`): METAR history (`scripts/metar_local.py`), any-day
  ADS-B history from adsb.lol (`scripts/adsblol_history.py`), fog/clear day picker, a checkpointed
  leave-days-out comparison (`src/train_wx_folds.py`, `src/train_prod_check.py`), `src/lib/weather.py`.
  Result: visibility and ceiling help on adsb.lol days (+11 %) and little on the production source
  (+2.1 %, below the pre-set bar); no model changed.
- Arc 2 groundwork (`docs/AGENT_ML_PLAN.md`, steps 1–4 + 3b, no compute): `src/lib/agent_ml` (policy, append-only
  hash-chained ledger, session, fakes, chance check), frozen templates `experiments/_templates/`,
  `scripts/agent_ml.py --dry-run`, `scripts/agent_ml_chance.py`, 28 adversarial cases. No live LLM yet.
- Experiment specs: `folds.kind: holdout` (a fixed test set) and per-arm `train_days` (learning curves);
  refuses a pool that contains a held-out day.
- Usable-day gate `src/lib/dq.py` + `scripts/day_quality.py` (≥ 16,500 training rows and ≥ 95 % confirmed
  touchdowns per day); on the 27 production days: 21 usable, 6 thin (the 180 s-cadence days).
- `docs/DATA_SCALEUP_PLAN.md`: load the 2023-01 … 2024-05 monthly days, with usability rules written first.

### Fixed
- App: the chat question vanished after Enter on a freshly started App (and the `/chat` link showed
  "Page not found"). Streamlit 1.38 gave the first run after a page switch another page hash, so
  the chat input's widget id changed between runs and its value was dropped. `app/pagefix.py`
  aligns the hash; tested live on three fresh starts.
- Chat `chat-v2.2.3`: citations match file names case-insensitively; a tool the turn really
  called may be named in the answer (doc-05, live golden set 43/44).
- App: the headroom tile rounds like the ops briefing (SMALL-1).

## [1.1.0] - 2026-09-18

The MLOps arc completed — all eight tracks of `docs/MLOPS_PLAN.md` done.

### Added
- Retraining automation (Track 6): `skywatch_retrain` chains a full Gold rebuild → training →
  the promotion gate for both models in one workflow, deployed paused, demonstrated live end
  to end (~9 min).
- Release management (Track 7): this changelog, a tag-triggered GitHub Release workflow, and a
  rollback procedure practiced live (both a model-alias rollback and the process for a code
  rollback).
- Governance (Track 8): `docs/RUNBOOKS.md`, `docs/MODEL_CARDS.md`, `docs/MLOPS_ARCHITECTURE.md`,
  and a real `<catalog>.ml.promotion_audit` table recording every promotion decision — model,
  challenger, prior champion, verdict, and whether it was actually applied.

### Changed
- `eta_touchdown@champion` v9 refreshed into live serving — `skywatch_score_eta` re-run so
  predictions and click-to-predict's Volume export both reflect it.

## [1.0.0] - 2026-09-18

The project at "portfolio-complete" — three models, a live App and AI/BI dashboard, and a full
practiced MLOps arc (`docs/MLOPS_PLAN.md` Tracks 1-6) on top of Databricks Free Edition.

### Added
- **Model 1** — time-to-touchdown (LightGBM + Hyperopt), MAE 1.14 min, ~80% better than a
  naive baseline. Powers the arrival sequence, the live map, and click-to-predict.
- **Model 2** — arrival demand forecast; climatological mean beat a fine-tuned foundation
  model (Chronos-Bolt) on the available data — MASE 0.79.
- **Model 3** — rule-based irregularity flags (emergency / go-around / holding), a deliberate
  decision over a learned classifier once the label volume proved 10-40x too thin.
- Databricks App (Streamlit) + an AI/BI dashboard, both reading batch-scored Delta tables
  (Free Edition has no model-serving endpoints).
- **MLOps arc**: a pytest suite + `ruff` in CI on every PR (Track 1/2); a second, isolated
  `staging` environment with its own catalog and a dedicated `skywatch-ci` service principal
  (Track 3); a promotion gate for both models — a challenger is scored against the current
  champion and only a human's explicit `apply=true` run ever flips `@champion` (Track 4);
  DIY drift/performance/freshness monitoring, since Lakehouse Monitoring isn't available on
  Free Edition (Track 5); a retraining workflow chaining gold-rebuild → train → gate for both
  models, demonstrated live end to end (Track 6).

### Changed
- `eta_touchdown@champion` promoted v7 → v9 (MAE 1.144 → 1.139) — the first real promotion
  through the Track 4 gate, not a test artifact.
