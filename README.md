# SkyWatch

[![Platform](https://img.shields.io/badge/platform-Databricks%20Free%20Edition-FF3621?style=flat-square&logo=databricks&logoColor=white)](https://www.databricks.com/product/faq/free-edition)
[![Deploy](https://img.shields.io/badge/deploy-Databricks%20Asset%20Bundle-1B3139?style=flat-square)](databricks.yml)
[![App](https://img.shields.io/badge/app-Streamlit-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)](app/)
[![Models](https://img.shields.io/badge/models-LightGBM%20%C2%B7%20Chronos--Bolt%20%C2%B7%20rules-blueviolet?style=flat-square)](pitch.md)

An **Arrival Manager** for Atlanta airport (KATL), built end to end on **Databricks Free Edition**.
It turns the free ADS-B transponder stream into per-flight touchdown predictions, a 3-hour
arrival-demand forecast, rule-based irregularity flags, and an AI assistant that has to show its
work — served through a Databricks App and an AI/BI dashboard.

**Demo:** a 2-minute silent walkthrough with captions — [watch it below](#demo).

## Results at a glance

| What | Result | Evidence |
|---|---|---|
| **Model 1 — time to touchdown** (LightGBM + Hyperopt, MLflow) | test **MAE 1.14 min** vs 5.85 min for a distance ÷ speed baseline (**80% better**) | [`docs/MODEL_CARDS.md`](docs/MODEL_CARDS.md) |
| **Model 2 — arrival demand, next 3 h** (bake-off, climatology won) | **MASE 0.79**; beats seasonal-naive by 21% and zero-shot Chronos-Bolt by 44% | [`docs/ML_ROADMAP.md`](docs/ML_ROADMAP.md) §Model 2 |
| **Promotion gate** (`@champion` / `@challenger`, audited) | A Transformer challenger was **blocked twice** (MAE 1.19 and 1.27 vs 1.14); the simpler model kept serving | [`docs/M1_TRANSFORMER_PLAN.md`](docs/M1_TRANSFORMER_PLAN.md) |
| **Chat agent** (Llama 4, Unity Catalog functions over MCP, grounding check, citations) | **43/44** on a golden question set, three full runs | [`docs/CHAT_KNOWLEDGE_PLAN.md`](docs/CHAT_KNOWLEDGE_PLAN.md) |
| **One refresh job** (Lakeflow, 9 tasks: ingest → features → 3 models → AI briefing) | ready in **about 8 minutes** | [`docs/DEMO_REFRESH_PLAN.md`](docs/DEMO_REFRESH_PLAN.md) |

**What this shows:** tracked and tuned models with an honest baseline; a registry with a promotion
gate that can say no; an LLM agent with tools, grounding and evaluation; reproducible deployment
(Asset Bundle, CI, staging) on a free tier. The engineering stories are in
[`docs/LESSONS.md`](docs/LESSONS.md).

- **The pitch (no code):** [`pitch.md`](pitch.md)
- **The full plan + Free Edition ↔ Production capability matrix:** [`docs/ML_ROADMAP.md`](docs/ML_ROADMAP.md)
- **What comes next:** [`docs/CAPABILITIES_ROADMAP.md`](docs/CAPABILITIES_ROADMAP.md)
- **Production MLOps arc (done — CI, environments, promotion gates, monitoring, retraining, releases, governance):** [`docs/MLOPS_PLAN.md`](docs/MLOPS_PLAN.md)
- **MLOps architecture, runbooks, model cards:** [`docs/MLOPS_ARCHITECTURE.md`](docs/MLOPS_ARCHITECTURE.md) · [`docs/RUNBOOKS.md`](docs/RUNBOOKS.md) · [`docs/MODEL_CARDS.md`](docs/MODEL_CARDS.md)
- **Run it yourself:** a Databricks workspace is required (the App needs a login), so there is no public demo. See [Deploy](#deploy-via-databricks-asset-bundle).

---

## Demo

[![SkyWatch — 2-minute silent walkthrough](docs/media/skywatch_video_thumb.png)](docs/media/SkyWatch_showcase.mp4)

**[Watch the 2-minute walkthrough](docs/media/SkyWatch_showcase.mp4)** (2:18, captions, no sound): the
live dashboard (inbound aircraft with predicted touchdown times, the 3-hour demand forecast against
runway capacity), the MLflow runs, the Unity Catalog model registry, the promotion gate, the chat
agent with its checked answer, and the Lakeflow refresh job.

The video file is always the latest recording: `docs/media/SkyWatch_showcase.mp4`.

---

## What SkyWatch does — the Arrival Manager

*The one-page version. Full pitch: [`pitch.md`](pitch.md).*

At a busy hub like Atlanta, **arrival demand is spiky** — sometimes more aircraft want to land in
a 15-minute window than the runways can accept. Controllers absorb the overflow with holding and
vectoring, which burns fuel and pushes delay downstream, and it's hard to see coming. Real
systems that manage this (Eurocontrol AMAN, FAA TBFM) are expensive infrastructure. The signal
they run on — live aircraft position and speed — is exactly what **ADS-B transponder data gives
us for free**.

SkyWatch turns that free stream into an **Arrival Manager** built on two models:

| | **Model 1 — Time-to-touchdown** | **Model 2 — Arrival demand forecast** |
|---|---|---|
| **Question** | For *this* aircraft, right now, how many minutes until it lands at KATL? | How many aircraft will land in each future 15-minute bin, out to +3 h? |
| **ML shape** | Tabular **regression** — one row per position report | Univariate **time-series forecast** — one value per 15-min bin |
| **Label** | `minutes_to_touchdown`, self-supervised from detected landings on historical trajectories | count of landings per bin (same detection, aggregated) |
| **Algorithm** | LightGBM + Hyperopt, ~480k reports / 24 days | bake-off (seasonal-naive, AutoETS/ARIMA, Chronos-Bolt); **climatological mean** won |
| **Result** | **MAE ≈ 1.14 min** vs a 5.9 min "distance ÷ speed" baseline (~80% better) | **MASE 0.79** — beats seasonal-naive, and zero-shot Chronos by ~50% |
| **Powers** | the **arrival sequence**, the **live map**, and **click-to-predict** in the App | the **demand curve + surge alerts** vs the Airport Acceptance Rate |

**How they combine:** Model 1's per-flight ETAs cover **0–45 min out** (real airborne aircraft,
precise); Model 2's statistical forecast covers **45 min – 3 h** (aircraft not yet airborne or in
range). Stitched together they give one continuous "arrivals expected" curve against the runway
capacity line.

> **Analogy:** Model 1 is Google Maps ETA for each individual car heading toward a bridge.
> Model 2 is the rush-hour traffic forecast for that bridge over the next 3 hours. Together you
> know both *who arrives when* and *whether the total will exceed what the bridge can handle.*

A third strand — **Model 3, irregularity early-warning** (holding / go-around / emergency) —
ships as **geometry + squawk rules rather than a learned classifier**. Two rounds of
investigation (9 days, then 24 days at a finer sampling rate) showed the same thing: of 159
detected "holds", **zero** were aircraft that then landed — all persistent loiterers. KATL
doesn't hold arrivals in clear weather, and clear-weather days are all the archive has. Deciding
that on evidence rather than shipping a weak model is itself part of the story — see
[`pitch.md`](pitch.md).

---

## Architecture

![SkyWatch architecture: sources, medallion pipeline, models with a promotion gate, AI agent, serving](docs/media/skywatch_architecture.png)

The detailed data flow, table by table:

```mermaid
flowchart TD
    subgraph SRC[" Data sources "]
        A1["live ADS-B<br/>adsb.lol"]
        A2["historical readsb-hist<br/>1st of each month"]
    end

    subgraph ING[" Ingestion "]
        B1["poller.py<br/>Trigger.AvailableNow"]
        B2["backfill_local.py<br/>off-platform, spatial-filtered"]
    end

    V[("UC Volume<br/>skywatch.core.landing")]

    subgraph MED[" Lakeflow medallion pipeline (serverless, triggered) "]
        C0["Auto Loader<br/>cloudFiles, *.json"]
        C1["Bronze<br/>bronze_aircraft"]
        C2["Silver<br/>silver_positions"]
        C0 --> C1 --> C2
    end

    subgraph GOLD[" Gold — build_gold.py (full / serving) "]
        D1["gold_tracks · congestion · holding<br/>touchdowns · kpis"]
        D2["gold_arrival_tracks — M1 set"]
        D3["gold_demand_15m — M2 series"]
        D4["gold_irregularities — M3 rules"]
    end

    subgraph TRAIN[" Train + register "]
        E1["train_eta.py"]
        E2["forecast_demand.py"]
    end
    REG[("UC Model Registry<br/>eta_touchdown@champion<br/>demand_forecast@champion")]

    subgraph SCORE[" Batch scoring (jobs) "]
        F1["score_eta.py"]
        F2["score_demand.py"]
        F3["score_irregularities.py"]
    end

    subgraph SERVE[" Serving "]
        G1["AI/BI dashboard<br/>Genie Code authored"]
        G2["Databricks App<br/>Streamlit"]
    end

    A1 --> B1
    A2 --> B2
    B1 --> V
    B2 --> V
    V --> C0
    C2 --> D1 --> D2
    D1 --> D3
    D1 --> D4
    D2 --> E1
    D3 --> E2
    E1 --> REG
    E2 --> REG
    D1 --> F1 & F2 & F3
    REG --> F1
    REG --> F2
    F1 --> G1
    F2 --> G1
    F3 --> G1
    F1 --> G2
    F2 --> G2
    F3 --> G2
    REG -. in-process load, click-to-predict .-> G2

    classDef src fill:#dbeafe,stroke:#2563eb,color:#1e293b
    classDef ingest fill:#fef3c7,stroke:#d97706,color:#1e293b
    classDef medallion fill:#dcfce7,stroke:#16a34a,color:#1e293b
    classDef gold fill:#fef9c3,stroke:#ca8a04,color:#1e293b
    classDef train fill:#fee2e2,stroke:#dc2626,color:#1e293b
    classDef serve fill:#ede9fe,stroke:#7c3aed,color:#1e293b
    classDef store fill:#f1f5f9,stroke:#475569,color:#1e293b

    class A1,A2 src
    class B1,B2 ingest
    class C0,C1,C2 medallion
    class D1,D2,D3,D4 gold
    class E1,E2,F1,F2,F3 train
    class G1,G2 serve
    class V,REG store
```

**Free Edition has no model-serving endpoints**, so a scheduled job batch-scores the current
picture to Delta and the dashboard + App read those tables. The App's *click-to-predict* panel
is the one exception — it loads `eta_touchdown@champion` into the app process and calls it
directly (via a UC Volume export, not the model registry — see [`app/README.md`](app/README.md)
for why).

## Repo layout

| Path | What |
|---|---|
| `src/poller.py` | live ADS-B poller (adsb.lol) → landing Volume |
| `src/pipeline_medallion.py` | Lakeflow DLT — Bronze + Silver (streaming) |
| `src/build_gold.py` | Gold tables — plain SQL, `full` / `serving` modes |
| `src/eta_features.py` | shared Model 1 feature module (`%run` from train + score) |
| `src/train_eta.py` · `src/score_eta.py` | Model 1 — train / tune / register · batch score |
| `src/demand_lib.py` · `src/forecast_demand.py` · `src/score_demand.py` | Model 2 — shared lib · backtest + register · batch score |
| `src/score_irregularities.py` · `src/train_hold_risk.py` | Model 3 — live rule flags · the dormant hold-risk classifier (early-exits until real holds exist) |
| `src/skywatch_arrival_dashboard.lvdash.json` | the AI/BI dashboard definition (captured via `bundle generate dashboard`) |
| `scripts/backfill_local.py` | off-platform historical download → `fs cp` to the Volume |
| `app/` | the Streamlit Databricks App: dashboard, chat page (`chat.py`), `app.yaml` |
| `src/lib/` · `app/lib/` | shared pure modules (chat turn loop, grounding check, docs index); `app/lib` is generated by `scripts/sync_app_lib.py` |
| `tests/` | pytest suite incl. `chat_golden.json` (44-question golden set) |
| `resources/*.yml` | Asset Bundle — pipeline, jobs, app, all deployed via DAB |
| `docs/` | `ML_ROADMAP.md` (the plan), `MLOPS_PLAN.md` (production MLOps arc), `media/` (the demo video) |

## Unity Catalog layout

| Schema | Holds |
|---|---|
| `skywatch.core` | the landing Volume (`skywatch.core.landing`) + the original SkyWatch Lite demo tables |
| `skywatch.stream` | the Arrival Manager pipeline — `bronze_*`, `silver_positions`, `gold_*`, and the scoring outputs (`predictions`, `demand_forecast`, `irregularity_flags`) |
| `skywatch.ml` | registered models (`eta_touchdown`, `demand_forecast`) with `@champion` / `@challenger` aliases |

## Deploy via Databricks Asset Bundle

Everything is IaC. One-time:

```bash
databricks auth login --host https://<your-workspace>.cloud.databricks.com --profile skywatch
# put that host into databricks.yml -> targets.dev.workspace.host
export DATABRICKS_CONFIG_PROFILE=skywatch
```

Then:

```bash
databricks bundle validate -t dev
databricks bundle deploy   -t dev          # pipeline + jobs + app + dashboard

# run pieces on demand (jobs deploy PAUSED — Free Edition quota):
databricks bundle run skywatch_medallion       -t dev --full-refresh-all   # rebuild Bronze/Silver
databricks bundle run skywatch_gold            -t dev                      # rebuild Gold
databricks bundle run skywatch_train_eta       -t dev                      # retrain Model 1
databricks bundle run skywatch_forecast_demand -t dev                      # retrain Model 2
databricks bundle run skywatch_score_eta       -t dev                      # score current picture
databricks bundle run skywatch_arrival_manager -t dev                      # start / restart the App
```

Dashboards are authored in **Genie Code** (agentic) and captured back to the repo with
`databricks bundle generate dashboard`. See `docs/ML_ROADMAP.md` §2.1 for the Genie-Code vs
repo-code split.

## Resuming development on a different machine

This project moves between machines sometimes. Everything needed to pick it up cleanly lives in
git — nothing is kept only on one machine, and in-progress work stays on a feature branch with
an open PR (not `main`) until it's verified live, so the branch list itself shows what's unfinished.

1. **Clone, then find the active work**: `git clone` this repo, then `git branch -r` (or
   `gh pr list`) to see open branches/PRs — that's what's in flight.
2. **One-time auth per machine**: `databricks auth login --profile skywatch` (interactive,
   browser login — the workspace host is already in `databricks.yml`, see
   [Deploy via Databricks Asset Bundle](#deploy-via-databricks-asset-bundle) above). CLI auth
   profiles are local credentials and are deliberately never committed.
3. **Local test env**: `pip install -r requirements-dev.txt`, plus a JDK 11/17 on `PATH` for
   `pytest` (that file's own header comment has a no-root install method:
   `pip install install-jdk && python -c "import jdk; jdk.install('17', jre=False)"`).
4. **Context — fastest path for a human or a fresh assistant session with zero prior history**:
   read `docs/ML_ROADMAP.md` (overall plan) and `docs/MLOPS_PLAN.md` (the production MLOps arc)
   first. Any `docs/*_PLAN.md` doc's own **Progress log** section at the bottom is the
   up-to-the-minute checkpoint for in-progress work, written so a session that's never seen the
   conversation history can resume without re-deriving context.

**Where work stands:** the next steps are ranked in [`docs/CAPABILITIES_ROADMAP.md`](docs/CAPABILITIES_ROADMAP.md);
each arc's own plan doc has a Progress log at the bottom.

## Historical backfill (Model training data)

`readsb-hist` only has the **1st of each month**. Downloading it on serverless would blow the
Free Edition quota, so `scripts/backfill_local.py` runs off-platform — downloads each global
snapshot, keeps only aircraft within a radius of the airport (~1% of each file), wraps them in
the same envelope the live poller uses, then:

```bash
python scripts/backfill_local.py --out ./_backfill --months 15 --interval 60 --radius-nm 100
databricks fs cp -r ./_backfill/backfill dbfs:/Volumes/skywatch/core/landing/backfill
databricks bundle run skywatch_medallion -t dev --full-refresh-all
databricks bundle run skywatch_gold -t dev
```

Current Silver history: **50 days** (≈ 5 M rows).

## Data sources

- **Live:** [adsb.lol](https://adsb.lol) `/v2/point/<lat>/<lon>/<radius>` — open, no key, ODbL,
  ADSB-Exchange-v2 schema. Any compatible host works via the `api_base_url` bundle var.
- **Historical:** `samples.adsbexchange.com/readsb-hist` — free, CC-BY-NC, credit "ADS-B Exchange".

## Free Edition constraints this design respects

Serverless only · one SQL warehouse · **one active Lakeflow pipeline** · batch not continuous
(`Trigger.AvailableNow`) · **no custom model serving** → batch score to Delta + in-app model
load · **no Lakehouse Monitoring** → DIY drift/accuracy notebook (planned) · limited/gated GPU →
Model 2 fine-tune stays a documented option · **max 3 Apps, 24 h auto-stop** →
`skywatch_app_keepalive` job · daily usage quota → jobs deploy PAUSED, run on demand.

## Origins

SkyWatch started as **"SkyWatch Lite"** — a minimal historical-airspace-analytics demo
(`src/skywatch_lite.py`, `skywatch.core.gold_*`): a few minutes of ADS-B Exchange sample data
through a medallion pipeline into one dashboard. That demo still deploys; the Arrival Manager is
what it grew into.
