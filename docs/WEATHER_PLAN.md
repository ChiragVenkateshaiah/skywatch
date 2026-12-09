# SkyWatch — Arc 1: weather for Model 1

Started 2026-12-04, after Arc 0 (launch). Roadmap items: **DATA-3** (more days) → **M1-WX**
(weather features) → the promotion gate decides. M2 (demand) gets a weather covariate only if M1
shows a signal (§7). Ranking and triggers live in `docs/CAPABILITIES_ROADMAP.md`; this file is
the executable plan and, at the bottom, the progress log.

## 1. Why

Model 1 predicts minutes-to-touchdown with MAE 1.14 min against a 5.85 min baseline. Its blind
spot is known and documented (`docs/MODEL_CARDS.md`): every training day is a clear-weather day,
so the model has never seen what wind, low visibility or a low ceiling do to an approach. Real
arrivals slow down in bad weather. Weather is the most natural feature to add, and hiring
managers ask the same question about any ETA model: *"did you try weather, and how do you know it
helped?"*

The goal is **not** "make the number smaller". It is a fair, controlled experiment through the
existing promotion gate. A HOLD ("weather did not help on this data, and here is why") is a
complete, documented result, as in the Transformer arc (`docs/M1_TRANSFORMER_PLAN.md`).

## 2. Checked live before writing this plan (2026-12-04)

| Question | Result |
|---|---|
| Does the roadmap's source, `aviationweather.gov`, give METAR **history**? | **No.** `…/api/data/metar?ids=KATL&date=20260901_120000Z` returns `Invalid value for date`; the API serves recent observations only. It is fine for the **live** path. |
| Is there a free, keyless METAR **history**? | **Yes.** The Iowa Environmental Mesonet ASOS archive (`mesonet.agron.iastate.edu/cgi-bin/request/asos.py`) returned the real KATL reports for 2026-09-01 (hourly plus specials: wind, visibility, sky cover and ceiling, raw METAR). Free to use; cite the source. |
| Do the new ADS-B days exist? | **Yes.** `readsb-hist` has 2026-11-01 and 2026-12-01 (HTTP 200), plus 2026-10-01. |
| Is there real weather to learn from today? | KATL reported `-RA BR` (light rain, mist) at 10:00 UTC on 2026-12-04, so the live path will meet non-clear conditions. |

Consequence for the roadmap: **M1-WX's training source is the Iowa archive; aviationweather.gov is
only the live source.** (Roadmap row to be corrected once PR #63 is merged.)

## 3. Honest expectation

The training days are the 1st of each month. If most of them are clear, weather features will have
little variance to learn from, and the likely result is **HOLD** (no gain beyond the noise band).
So the plan measures that first and decides what to claim:

- **Step 0 reports the weather mix of the training days before any model work** (share of
  VFR / MVFR / IFR hours, wind and visibility spread). If almost every arrival is VFR, the plan
  still runs (it is cheap) but the write-up says plainly that the data cannot show the effect.
- The two new days (November, December) may add bad-weather examples. Whether they do is
  checked, not assumed.

## 4. Design

**Weather table.** `skywatch.stream.silver_metar` — one row per METAR/SPECI: `obs_ts`, wind
direction / speed / gust (kt), visibility (sm), lowest ceiling (ft), flight category
(VFR / MVFR / IFR / LIFR), precipitation flag, raw text. Written from the Iowa archive by a local
script (like `backfill_local.py`: off-platform download, small upload); the live scorer appends
from aviationweather.gov.

**Features added to Model 1** (all derived from the latest METAR **at or before** the position
report, never after — no leakage; reports older than 90 min count as missing):

| Feature | Meaning |
|---|---|
| `wx_wind_kt`, `wx_gust_kt` | surface wind speed and gust |
| `wx_headwind_kt`, `wx_crosswind_kt` | wind components against the runway heading (KATL's runways are 08–10 and 26–28, so about 090° / 270°; the exact runway in use is not known per aircraft, so the components use the nearer of the two) |
| `wx_vis_sm` | visibility |
| `wx_ceiling_ft` | lowest broken/overcast layer (a large value when clear) |
| `wx_ifr` | 1 when the flight category is IFR or LIFR |
| `wx_age_min` | age of the METAR used (a quality flag the model may use) |

Missing weather stays NaN (LightGBM handles it) and is counted in the run's metrics.
`src/eta_features.py` remains the one shared feature module for training and scoring, so the
train/serve parity assertion covers the new columns.

**The experiment is a three-way comparison**, so that "more data" and "weather" are not mixed:

| Model | Days | Features |
|---|---|---|
| A — champion (v9) | existing | 18 current |
| B — retrained, no weather | existing + Nov + Dec | 18 current |
| C — retrained, weather | existing + Nov + Dec | 18 current + weather |

C vs B is the weather effect. B vs A is the data effect. All three are scored on the **same
held-out day** with the same MAE-by-distance-band report; the existing gate
(`evaluate_gate`, `promotion_audit`) judges C against the champion, and the ablation table goes
into the model card.

## 5. Steps

| # | Step | Where / cost | Done when |
|---|---|---|---|
| 0 | Download METAR for every training day from the Iowa archive; profile the weather mix | local, no Databricks quota | a table of VFR / MVFR / IFR share per day, in this file's log |
| 1 | **DATA-3:** `backfill_local.py --dates 2026-11-01,2026-12-01`; upload to the Volume; `skywatch_medallion` full refresh; `skywatch_gold` | local download + a medallion run (the costly step on Free Edition) | `silver_positions` has the two new days; the arrival count is logged |
| 2 | `scripts/metar_local.py` → `silver_metar` (Delta); unit tests for the as-of join and the wind components (no Spark needed for the pure functions) | local + one small upload | the table covers all training days; join coverage reported |
| 3 | Add the weather features to `src/eta_features.py` (+ tests); train B and C through `skywatch_train_eta` (a `use_weather` flag), same split | one train job each (Hyperopt, 24 trials) | both runs in MLflow with identical settings except the flag |
| 4 | Gate: `skywatch_promote_eta` for C; read the audit row | one short job | a `promotion_audit` row, PROMOTE or HOLD, with reasons |
| 5 | Live path (only if C is promoted): METAR fetch in the scoring job, `silver_metar` append, parity check, App caption shows the weather used | small | one scored run with `wx_age_min` filled |
| 6 | Write-up: model card section, `docs/LESSONS.md`, README results row, new video clip + post | local | merged |

Run steps in order; stop and report after step 0 and after step 4.

## 6. Decision rules (written before the results)

- **PROMOTE C** only through the existing gate. In addition, the write-up claims a weather effect
  only if C beats **B** (not just A) by more than the gate's noise band on the same test day.
- **HOLD C** if it does not beat B beyond the noise band. The result is documented with the
  weather-mix table from step 0 as the likely reason, and the weather table and feature code stay
  in the repo (they cost nothing to serve while the flag is off).
- **No cherry-picking:** one Hyperopt budget (24 trials) for B and C; no extra search for C.

## 7. Out of scope (documented, not started)

- **M2 weather covariate and Chronos fine-tuning (M2-FT):** only if step 4 shows M1 benefits.
- **Learned Model 3 / more holding labels (M3-LBL):** still waits for label volume.
- **Weather in the chat tools:** a `get_weather` tool is a small follow-up once the table exists.
- **TAF / forecast weather:** M1 only needs current conditions.

## 8. Risks

| Risk | Handling |
|---|---|
| The training days are almost all clear, so nothing can be learned | Measured in step 0; reported honestly; HOLD is acceptable |
| Time-join leakage (a METAR after the report) | the join takes only `obs_ts <= snapshot_ts`; a unit test with a METAR one minute later |
| Free Edition quota (full medallion refresh, two trainings) | steps are separated; each stops by itself; check the warehouse state before step 1 |
| IEM service limits | one request per day range, cached to local CSV; credit the source in `README.md` |
| The live METAR fetch fails | the feature is NaN and `wx_age_min` marks it; the turn is not blocked |

## 9. Progress log

### 2026-12-05 — Step 0 done: the weather mix of the monthly days

`python scripts/metar_local.py --dates ... --out <dir>` (IEM ASOS, KATL; hourly reports plus specials):

| Day | Reports | VFR | MVFR | IFR | LIFR | Max wind | Gusts | Min vis |
|---|---|---|---|---|---|---|---|---|
| 2026-07-01 (train) | 26 | 26 | – | – | – | 9 kt | 2 (max 17) | 9.0 sm |
| 2026-08-01 (train) | 30 | 25 | 5 | – | – | 10 kt | 0 | 7.0 sm |
| 2026-09-01 (test)  | 24 | 24 | – | – | – | 8 kt | 0 | 10.0 sm |
| 2026-10-01 (new)   | 29 | 19 | 4 | 1 | 5 | 10 kt | 0 | 0.5 sm |
| 2026-11-01 (new)   | 31 | 22 | 9 | – | – | 18 kt | 5 (max 23) | 7.0 sm |
| 2026-12-01 (new)   | 24 | 24 | – | – | – | 11 kt | 0 | 10.0 sm |

**Reading:** the current training days are almost all VFR and calm: no IFR, no wind over 10 kt, so
today's data cannot show a weather effect (as §3 expected). The test day, 2026-09-01, is 100 % VFR.
The new days add real variety: **2026-10-01 has fog (5 LIFR + 1 IFR reports, 0.5 sm)** and
**2026-11-01 has wind to 18 kt, gusts to 23 kt and 9 MVFR reports**. 2026-12-01 is clear.
Consequences: (1) DATA-3 should add **2026-10-01 and 2026-11-01** (and 2026-12-01 as a clear day);
(2) a clear test day cannot measure a weather effect, so the test set needs a weather day.

**Decision (2026-12-05, user): Option 1.** The held-out test day is **2026-11-01** (wind to 18 kt,
gusts to 23 kt). The clear days (2026-09-01 and 2026-12-01) are scored **separately** as extra
rows in the ablation, so the effect on clear days stays visible. Training days: 07-01, 08-01,
09-01, 10-01 (fog), 12-01. Set `eta_test_date=2026-11-01` for the B and C runs; the champion (v9)
is re-scored on the same day so all three models face the same test.

Script: `scripts/metar_local.py` (+ `tests/test_metar_local.py`). IEM answers HTTP 429 when asked
quickly; the script waits and retries.

### 2026-12-05 — Step 1 (part 1): the new ADS-B days are downloaded and uploaded

`backfill_local.py --dates 2026-10-01,2026-11-01,2026-12-01 --interval 60 --radius-nm 100`:
4320 snapshots, 0 missing, 0 errors, 331 MB, 61 min (off-platform, no quota). Uploaded to
`dbfs:/Volumes/skywatch/core/landing/backfill/` (24 hour folders per day, checked). **Not done
yet:** the medallion refresh (`skywatch_medallion --full-refresh-all`, then `skywatch_gold`), which
uses Databricks quota; run after a quota check.

### 2026-12-06 — Steps 1 and 2 done

**Step 1 (DATA-3).** `skywatch_medallion` (incremental) loaded Bronze for all three days but
Silver kept only 2026-12-01: `silver_positions` has `withWatermark("snapshot_ts", "15 minutes")`,
so once the batch reached 12-01 the 10-01 and 11-01 rows were dropped as late (bronze had them:
264,455 and 166,963 rows). A **Silver-only full refresh** fixed it in 30 s
(`databricks bundle run skywatch_medallion -t dev --full-refresh skywatch.stream.silver_positions`),
then `skywatch_gold`. No full refresh of Bronze was needed. Gold arrival segments per day:

| Day | Segments | Day | Segments |
|---|---|---|---|
| 2026-07-01 | 1,084 | 2026-10-01 | 1,142 |
| 2026-08-01 | 1,117 | 2026-11-01 (test) | 912 |
| 2026-09-01 | 1,082 | 2026-12-01 | 1,223 |

**Lesson:** when a backfill adds several days in one run, check Silver per day afterwards; a
newer day in the same batch can make the older days "late". The Silver-only refresh is the cheap fix.

**Step 2.** `skywatch.stream.silver_metar` created (164 reports, 6 days) from
`scripts/metar_local.py --emit-sql`; columns `obs_ts, wind_dir_deg, wind_kt, gust_kt, vis_sm,
ceiling_ft, flight_category, precip, raw`. Counts per day match the step 0 profile (IFR/LIFR 6 on
10-01; gusts 23 kt on 11-01). Next: step 3 (features in `src/eta_features.py`, the `use_weather`
flag, train B and C on test day 2026-11-01).


### 2026-12-06 — Step 3 built; the training pool is bigger than step 0 assumed

**Correction to step 0.** I profiled only 6 days, but Gold holds **27 monthly days** (2024-06 to
2026-12, about 700-1,200 arrivals each). METAR for all 27 (695 reports, plus 3 h padding before
each day for the 23:5x stub rows; 791 rows in `silver_metar`):

- 92 % VFR, 4 % MVFR, 2 % IFR, 1 % LIFR.
- **4 days with IFR/LIFR** (2025-02-01, 2025-07-01, 2026-06-01, 2026-10-01) and **7 windy days**
  (wind >= 15 kt or gust >= 25 kt: 2024-09-01, 2025-01-01, 2025-02-01, 2025-03-01, 2025-05-01,
  2025-07-01, 2026-11-01).

So the data *can* show a weather effect, but weather days are a small share (§3's worry is
reduced, not gone). The test-day decision (2026-11-01 windy, 2026-12-01 clear) stands.

**Built (no results yet).**
- `src/lib/weather.py`: the as-of join in pandas (latest METAR at or before the report, <= 90 min
  old, else NaN) plus runway components; `tests/test_weather.py` includes the leakage test (a METAR
  one minute later is never used). 8 features: `wx_wind_kt, wx_gust_kt, wx_headwind_kt,
  wx_crosswind_kt, wx_vis_sm, wx_ceiling_ft, wx_ifr, wx_age_min`.
- `src/train_eta_weather.py` + `resources/skywatch.weather.job.yml` (`skywatch_train_eta_weather`):
  one job that trains B and C with the same split, space, seed and budget (24 trials), scores the
  champion A on the same days, writes `skywatch.ml.weather_ablation`, applies the decision rules,
  and registers C as `skywatch.ml.eta_touchdown_wx@challenger`. It never touches
  `eta_touchdown@champion`.
- Split: test 2026-11-01 (+ 2026-12-01 separately); validation = latest day with >= 500 rows
  (2026-10-01, the fog day, then refit on train + val); everything else trains.
- **Why the gate is inside this notebook, not `promote_eta.py`:** that notebook scores champion and
  challenger on the same 18-feature frame; a weather model has 26 features. Promoting C to the real
  `@champion` would also need the live weather feed (step 5), so the decision rules here
  (`evaluate_gate` maths, C vs B and C vs A) are the "gate" for this experiment.
- Smoke run (2 trials per arm, only to prove the notebook works; **not a result**): job succeeded
  in about 2.5 minutes. The real run follows.

### 2026-12-06 — Steps 3 and 4: the result (24 trials per arm, test 2026-11-01 + 2026-12-01)

Job `skywatch_train_eta_weather` (17 min, serverless). MAE in minutes, by distance band; table
`skywatch.ml.weather_ablation`. A = champion v9 as deployed, B = retrained without weather, C =
retrained with the 8 weather features.

**Windy day 2026-11-01** (906 arrivals, 21,488 rows; wind 18 kt, gusts 23 kt, 9 MVFR reports)

| Band | Baseline | A champion | B no weather | C weather |
|---|---|---|---|---|
| 0-20 nm | 4.08 | 1.464 | 1.416 | **1.281** |
| 20-40 nm | 7.47 | 2.151 | 2.096 | **1.721** |
| 40-70 nm | 10.08 | 2.431 | 2.404 | **1.929** |
| 70-100 nm | 11.45 | 2.839 | 2.627 | **2.240** |
| **ALL** | 7.18 | 2.023 | 1.950 | **1.658** |

**Clear day 2026-12-01** (1,206 arrivals, 26,204 rows): A 1.256, B 1.175, **C 1.176** (every band
within 0.04 min of B).

**Decision rules (§6, written before the run):**
- Weather effect = C vs B. Windy day: **-15.0 % MAE** (1.950 → 1.658), far above the 2 % claim bar,
  better in every band. Clear day: **-0.1 %**, no effect. This is the expected shape: weather
  features help when there is weather and do nothing when there is none.
- Data effect = B vs A: 3.6 % better on the windy day, 6.5 % on the clear day (more days of data).
- C vs A (champion): +18.0 % on the windy day, +6.4 % on the clear day; no band regression on
  either day (max +0.035 min). By the gate maths, C passes against the champion.
- No band of C is worse than B by more than 0.035 min on the clear day.

**Honest limits (to state in any write-up):**
1. **One windy test day.** 906 arrivals is a lot of rows but one weather situation; this is a
   strong signal, not a proof. The next check is a second weather day held out (e.g. the fog day
   2026-10-01 or 2025-02-01) and a second seed.
2. The effect is measured offline on a day the model never saw; nothing was tuned on the test day
   (validation = 2026-10-01).
3. `eta_touchdown@champion` is **unchanged**. C needs the live weather feed (step 5) before it can
   serve, and the App's score job would need the same features at scoring time.

Registered: `skywatch.ml.eta_touchdown_wx` v2 as `@challenger` (v1 is the 2-trial smoke run, ignore).
Weather ablation rows: `skywatch.ml.weather_ablation`.

**Decision needed before step 5:** (a) confirm the result on a second weather day first (about 17
more minutes of serverless), then build the live path; (b) build the live path now; (c) stop here
and write it up (step 6) as an offline result.

### 2026-12-07 — Second weather day (decision (a)); rule written before the run

Held-out day **2026-10-01** (fog: 5 LIFR + 1 IFR reports), clear day 2026-12-01 as before; same
recipe, budget and seed. 2026-11-01 now sits in train/validation. Writes
`skywatch.ml.weather_ablation_fog`; registers nothing.
**Rule:** the weather claim is *confirmed* if C beats B by at least 2 % MAE on 2026-10-01 overall
with no band worse by more than 0.15 min. Otherwise the claim is narrowed to "wind day only".
Fog affects only some hours of the day, so a smaller effect than on the windy day is expected.

**Result (job succeeded, 21 min): NOT confirmed.** MAE in minutes:

| Day | A champion | B no weather | C weather | C vs B |
|---|---|---|---|---|
| 2026-10-01 fog (held out) | 1.665 | **1.592** | 1.870 | **17.5 % worse**, every band worse |
| 2026-12-01 clear | 1.256 | 1.189 | **1.124** | 5.5 % better |

**Reading.**
- By the rule, the claim is not confirmed. The rule's fallback ("wind day only") is too generous in
  the light of this result: a feature set that gains 15 % on one unseen day and loses 17.5 % on
  another is **not a reliable improvement**. Treat the weather effect as **inconclusive**.
- The clear day moved from -0.1 % to +5.5 % between the two runs (different train/validation days),
  so differences of about 5 % are within run-to-run variation here.
- Likely cause (a hypothesis, not tested): weather is almost constant for hours and only 27 days
  exist, so the 8 features can act as a fingerprint of the training day instead of a physical
  signal. Few days have fog or strong wind.

**Decision (proposed): HOLD.** `eta_touchdown@champion` stays; no live weather path (step 5);
write up the result as inconclusive (step 6). `eta_touchdown_wx@challenger` must not be promoted.
What would settle it: many more weather days, or leave-one-day-out over all weather days with fewer,
physically motivated features (e.g. only headwind and crosswind) — a new experiment with its own
rule, not a tweak of this one.

### 2026-12-07 — Free check: are there enough fog days, and does the daily source work?

**Fog days (IEM history 2024-01-01 to 2026-12-06, busy hours 12-02 UTC):** IFR/LIFR in >= 1 hour:
299 days; >= 3 hours: 182; **>= 6 hours: 73**. Windy (>= 15 kt or gust >= 25) >= 6 hours: 62 days.
So fog days are not scarce; the 1st-of-month archive was the limit.

**Daily source:** `github.com/adsblol/globe_history_<year>` has a release per day (prod ~2.1 GB;
ODbL / CC0, see its LICENSE files). One day (2025-02-01) was read in memory (no extraction) and
resampled to one row per aircraft per minute within 100 nm: 3,238 aircraft files out of 56,518,
about 7 min on one core. Field coverage: callsign 99 %, type 98 %, speed 99 %, vertical rate 81 %,
selected altitude 73 % (both higher than our current archive).

**Same day, both sources (airborne rows within 100 nm):**

| | ADS-B Exchange (current) | adsb.lol daily |
|---|---|---|
| Airborne rows | 171,497 | 153,665 (90 %) |
| Aircraft | 3,492 | 3,196 (92 %) |
| Below 10,000 ft | 103,022 | 83,535 (81 %) |

**Consequences for the new experiment:**
1. Usable, with less low-altitude coverage; touchdown detection must be checked on one converted
   day before downloading more.
2. **All days in the experiment (fog and clear) must come from the same source.** Mixing would make
   the source look like weather.
3. Size for ~40 days: ~85 GB download (delete each tar after conversion), ~5 h of conversion on one
   core (about 1.5 h on four), then upload and the medallion/gold run (quota). Load days in date
   order and check Silver per day (the watermark lesson).

### 2026-12-07 — Converter built; one-day check against the current source passed

`scripts/adsblol_history.py` (+ tests) writes the same snapshot files as `backfill_local.py`.
2025-02-01 was loaded into a **separate** schema `skywatch.wxtest` (notebook `src/wxtest_silver.py`
runs the real pipeline functions as a batch; then `build_gold.py` with `schema=wxtest`; production
tables untouched):

| 2025-02-01 | ADS-B Exchange (`stream`) | adsb.lol (`wxtest`) |
|---|---|---|
| Landings (confirmed) | 1,021 (1,017) | 1,013 (1,011) |
| Model 1 training rows | 23,118 | 23,359 |
| Arrivals in training rows | 1,001 | 1,010 |

Hourly landing counts correlate 0.998. The lower low-altitude row count does not cost landings.
**Check passed.**

**Day list, by rule, fixed before downloading** (`scripts/pick_weather_days.py`, seed 42; from 71
eligible fog days and 482 clear days; one clear day of the same calendar month per fog day):
- fog (IFR/LIFR >= 6 busy hours): 2024-01-12, 2024-01-24, 2024-01-25, 2024-02-12, 2024-03-09,
  2024-03-26, 2024-03-27, 2024-09-13, 2024-11-03, 2024-12-27, 2024-12-28, 2025-01-27, 2025-02-11,
  2025-02-15, 2025-04-06, 2025-04-07, 2026-01-06, 2026-09-12, 2026-11-04, 2026-11-26
- clear: 2024-01-18, 2024-01-30, 2024-02-22, 2024-03-14, 2024-09-22, 2024-12-12, 2025-01-14,
  2025-01-17, 2025-01-28, 2025-02-24, 2025-02-26, 2025-03-03, 2025-09-06, 2025-11-17, 2025-11-29,
  2025-12-23, 2026-03-13, 2026-04-13, 2026-04-15, 2026-11-19

All 40 come from adsb.lol only. **Before any training** the experiment design (features, folds,
seeds, pass rule) is written here.

### 2026-12-07 — Experiment 2: design and pass rule (written before the data was built or any model fit)

- **Data:** the 40 listed days only, from adsb.lol, in `skywatch.wxtest` (the one-day check 2025-02-01
  is excluded).
- **Arms:** B = the 18 current features. C = B + **4 physical weather features**:
  `wx_headwind_kt, wx_crosswind_kt, wx_vis_sm, wx_ceiling_ft`.
- **Folds:** 5 folds; each holds out 4 fog days and their 4 matched clear days; train on the other 32.
  Every fog and clear day is tested exactly once.
- **No tuning:** both arms use the hyper-parameters and tree count of the champion model, unchanged.
- **Seeds:** 3 per arm and fold (30 fits). A day's score is the mean over seeds.
- **Metric:** MAE per held-out day (all rows), and separately on the rows reported in IFR/LIFR.
- **Gain** of a day = (B − C) / B.

**Pass rule — "weather helps in fog" is confirmed only if all three hold:**
1. C beats B on **at least 15 of the 20 fog days** (chance alone gives that about 2 % of the time);
2. the **mean gain over the fog days is at least 2 %**;
3. on the clear days C is on average **not more than 1 % worse** than B.

Anything else is "not confirmed", and the champion stays. A pass would justify a further step (the
live weather path); it does not by itself promote a model.

### 2026-12-07 — Coverage of 2024 days is thinner (found during the download, before any fit)

adsb.lol had far fewer receivers near KATL in early 2024. Reports below 5,000 ft: about 13,000 on
2024-01-12/24/25 against 58,778 on 2025-02-01. Loaded 2024-01-12 into `wxtest` to check: **938
landings** found, **616 confirmed** (2025-02-01: 1,013 / 1,011); 12,714 training rows (23,359).
2024-02-12 is partial (760 of 1,440 minutes; night hours missing).

**Decision: keep the day list and design unchanged.** B and C are compared on the same rows of the
same day, so thin coverage costs both arms alike; the rule requires >= 5,000 rows per day and
every day is checked before any fit. **Limit to state with the result:** 2024 days carry less data,
and the fog list has more 2024 days (11 of 20) than the clear list (6 of 20).

### 2026-12-07 — Checkpoints and pacing (user decisions)

| Stage | Checkpoint | Resume |
|---|---|---|
| Download (local) | one line per day in `download.log`; a day with ~1440 files is skipped | `bash ~/data/skywatch_adsblol/download.sh` |
| Upload | `uploaded.txt`, one line per day after a successful copy | `bash ~/data/skywatch_adsblol/upload.sh` |
| Table build | one job, `skywatch_weather_build` (re-run is safe: it overwrites the test tables) | `databricks bundle run skywatch_weather_build -t dev` |
| Trainings | every fit appended to `skywatch.ml.weather_folds` (30 fits) | `databricks bundle run skywatch_weather_folds -t dev` |

Pacing: one fold (6 fits) per run, with a report after each. The folds job also has a **daily
schedule (01:30 UTC)** that does the next unfinished fold by itself and **pauses itself** when all
30 fits are in. The schedule is switched on only after the build and the first fold have worked
(`--var=wx_folds_schedule=UNPAUSED`; to stop it: deploy without that variable, or pause the job).
A change of the data after fits exist makes the job refuse to continue.

### 2026-12-07 — Table build done; one thin day, decision before any fit

All 40 days built in `skywatch.wxtest` (933,288 training rows; median 24,232 per day). One fog day,
**2024-03-27**, has only 3,413 rows (139 confirmed landings; 1,105 landings were detected): the
receivers did not see the last low part of the approach (5th-percentile altitude within 4 nm: 1,525 ft
against 750 ft on 2025-02-01), so few landings are "confirmed". **Decision (user): keep the day; the
per-day floor is lowered from 5,000 to 3,000 rows, before any model was fitted.** Limit to state
with the result: that day's score is noisier.


### 2026-12-09 — Experiment 2: result (all 30 fits, 40 held-out days, data in `skywatch.wxtest`)

Table `skywatch.ml.weather_folds`; MAE in minutes, mean of 3 seeds (seed noise of B: 0.8 %).
B = 18 features, C = B + headwind, crosswind, visibility, ceiling. Same champion hyper-parameters.

**Pass rule (written before the run):** fog days won **18 of 20** (need 15); mean fog gain **+11.7 %**
(need +2 %); mean clear-day change **+13.4 %** (floor -1 %). **By the rule: CONFIRMED.**

| | Fog days (20) | Clear days (20) |
|---|---|---|
| C better than B | 18 | 18 |
| Median gain | +12.3 % | +9.7 % |
| Range | -4.1 % to +27.7 % | -3.6 % to +37.3 % |

Fog days where C lost: 2024-02-12 (-4.1 %, a partial day), 2026-09-12 (-1.8 %); 2025-04-06 was flat
(+0.5 %). On the rows reported in IFR (every fog day has some), C beat B on 16 of 20 days.

**What the result does and does not say.**
1. Weather helps Model 1 on this data, on many held-out days of both kinds (36 of 40 better).
   Experiment 1 (one windy day +15 %, one fog day -17.5 %) was noise-dominated; this one is not
   (40 days, seed noise 0.8 %).
2. **The gain is not specific to fog:** clear days gained as much as fog days (+13.4 % mean). So the
   result is "wind and sky information helps", not "fog needs special handling". The pass rule asked
   about fog; the clear-day clause only guarded against harm.
3. **The cause is not known.** Surface wind sets the runway flow (east or west), which changes the
   approach path; that is physical and useful. But the features could also mark the data era or
   receiver coverage (2024 days are thinner). Not tested yet.
4. Limits: fixed hyper-parameters (not tuned per arm); adsb.lol only, with thin 2024 coverage; the
   champion was trained on a different source, so **C is not compared with the champion here**.

**Open next steps (each needs its own decision):**
- *Which features carry the gain?* Ablation: wind only (headwind, crosswind) vs sky only
  (visibility, ceiling). 2 minutes of serverless per fold, no new data.
- *Is it an era proxy?* Re-run with the 2025-2026 days only, or add a "day index" feature to B.
- *Then:* the live weather path (plan step 5) and a gate run against the champion on the same source.

### 2026-12-09 — Experiment 3: what carries the gain? (rules written before any new fit)

Same 40 days, folds, seeds and champion hyper-parameters as experiment 2; B and C are **not re-run**
(their 30 fits stay in `skywatch.ml.weather_folds`). Four new arms, 60 more fits, appended to the same
table:

| Arm | Features | Question |
|---|---|---|
| W | B + headwind, crosswind | does wind alone do it? |
| S | B + visibility, ceiling | does sky alone do it? |
| F | B + one signed number, `wx_flow_kt` = wind component along the 08/26 axis, west positive | does the runway flow (east/west) explain it? |
| E | B + `era_day` (days since 2024-01-01), **no weather** | is it just the data era / coverage? |

Gain of an arm = mean over the 40 days of (B − arm) / B; "share" = arm gain / C gain (C = +12.6 %
over all 40 days, from experiment 2).

**Reading rules:**
1. **Era proxy:** E share >= 50 % → the weather result is suspect (era explains half or more);
   the claim is withdrawn until a source-balanced test exists.
2. **Wind carries it:** W share >= 80 %. **Sky carries it:** S share >= 80 %. If neither, both
   contribute (they may overlap).
3. **Runway flow explains it:** F share >= 70 % (one physical number does most of the work).
4. Shares are reported for fog days and clear days separately; the rule is applied to all 40.


### 2026-12-09 — Experiment 3 result, and one more confounder to rule out (rule written before the run)

Shares of C's gain (+12.6 % over all 40 days; 60 fits, table `skywatch.ml.weather_folds`):

| Arm | Gain | Share | Wins fog / clear |
|---|---|---|---|
| C all four | +12.6 % | 100 % | 18/20 · 18/20 |
| **S sky only** (visibility, ceiling) | +11.4 % | **90 %** | 18/20 · 18/20 |
| F signed east/west flow | +7.5 % | 59 % | 14/20 · 17/20 |
| W wind only | +4.2 % | 33 % | 12/20 · 14/20 |
| E era (day index), no weather | -1.4 % | -11 % | 8/20 · 8/20 |

By the reading rules: **not an era proxy** (rule 1: E share -11 % < 50 %); **sky carries it** (rule 2:
S share 90 % >= 80 %); wind alone does not (33 %); runway flow explains part (59 % < 70 %, rule 3 not met).

**Open confounder: season.** Visibility and ceiling follow the seasons (winter low cloud), and the
base model has no season feature (only hour of day and day of week). Arm **Q = B + `doy_sin`,
`doy_cos`** (day of year, no weather). **Rule:** Q share >= 50 % → season explains at least half of
the sky gain, and the claim becomes "season, with weather as its marker" until tested further. Q
share < 25 % → season is excluded. In between: partly.


### 2026-12-09 — Experiment 3 final: sky carries the gain; era and season are excluded

Arm Q (season, no weather): **-1.0 % overall (share -8 %)**, 10/20 wins on both fog and clear days.
By the rule (Q share < 25 %) **season is excluded**; era was excluded already (E: -1.4 %, share -11 %).
The same 40 days, folds, seeds and hyper-parameters; table `skywatch.ml.weather_folds` (105 fits).

| Arm | Adds to the 18 features | Gain over B | Wins (fog · clear) |
|---|---|---|---|
| C | headwind, crosswind, visibility, ceiling | +12.6 % | 18 · 18 |
| **S** | **visibility, ceiling** | **+11.4 %** (90 % of C) | 18 · 18 |
| F | signed east/west flow | +7.5 % | 14 · 17 |
| W | headwind, crosswind | +4.2 % | 12 · 14 |
| E | day index (era), no weather | -1.4 % | 8 · 8 |
| Q | day of year (season), no weather | -1.0 % | 10 · 10 |

**Finding.** Two numbers from the METAR, visibility and cloud ceiling, give almost the whole gain,
on clear days as much as on fog days (clear = VFR, but a ceiling of 3,500 ft still differs from no
cloud). Wind adds little once sky is known. **Hypothesis, not tested:** ceiling and visibility decide
whether approaches are flown visually or on instruments, which changes spacing and speeds. The
candidate for any live use is therefore the simple model **B + visibility + ceiling (arm S)**, and
the live feed only needs those two METAR fields.

**Still open:** (1) all of this is on adsb.lol days; the production source (ADS-B Exchange) and the
champion were not part of it; (2) fixed hyper-parameters; (3) thin 2024 coverage.


### 2026-12-09 — Experiment 4: does the sky effect hold on the production data? (rule written first)

**Data:** `skywatch.stream` (ADS-B Exchange, the champion's source), the 27 monthly days that have
METAR in `skywatch.stream.silver_metar` (2024-06-01 ... 2026-12-01; the 2025-09 to 2026-06 days are
sparse, ~4,000 rows each). **Arms:** B = the 18 features; S = B + visibility + ceiling (the arm the
ablation found). **Design:** leave-days-out, 5 folds (the sorted days dealt out in turn), the
champion's hyper-parameters, 3 seeds: 30 fits, checkpointed per fit; results in
`skywatch.ml.weather_prod_folds`. The champion is not scored (it saw most of these days).

**Pass rule — "the sky features help on the production source" only if all three hold:**
1. S beats B on **at least 19 of the 27 days** (chance alone: about 2.6 %);
2. the **mean gain is at least 2 %**;
3. **no day is worse than -10 %** (a sign of a fragile model).

Fewer than 19 wins or a gain below 2 % → "not confirmed on production data": the live path is not
built, and the result stays an offline finding on adsb.lol days.


### 2026-12-09 — Experiment 4 result: NOT confirmed on the production source (and what that means)

Job `skywatch_weather_prodcheck` (4 min, 30 fits), table `skywatch.ml.weather_prod_folds`. B vs S
(= B + visibility + ceiling) over the 27 monthly days of `skywatch.stream`:

**S won 18 of 27 days (need 19) · mean gain +2.1 % (need +2.0 %) · worst day -5.6 % (floor -10 %)
→ by the rule, NOT CONFIRMED** (it missed on the win count by one day).

Biggest gains: 2026-11-01 (+11.9 %, the windy day), 2026-06-01 (+9.7 %, IFR), 2024-08-01 (+9.8 %),
2026-03-01 (+7.7 %), 2024-09-01 (+7.1 %); biggest losses: 2025-03-01 (-5.6 %), 2024-12-01 (-2.9 %).

**Reading.** The sky features help much less on the production source (+2 %) than on the adsb.lol
days (+11 %). Possible reasons, not tested: B is weaker on adsb.lol (thin 2024 coverage), so there is
more to gain; the adsb.lol set has 20 foggy days against 4 in the production days; 12 of the 27
production days are sparse (180 s cadence). The honest summary is **"a real but small effect on the
production source, below the bar I set"**.

**Decision per the rules: no live weather path (step 5), no change to the champion.** Weather stays
an offline finding. A larger production-source test would need more production-source days with
fog (the ADS-B Exchange archive has only the 1st of each month); that is the only thing that could
change this, so Arc 1 is closed here.

**Arc 1 summary (for the model card, README and any post):**
1. Experiment 1 (ADS-B Exchange, 8 features, 2 test days): +15 % on a windy day, -17.5 % on a fog day.
   Not reliable; it was noise-dominated.
2. Experiment 2 (adsb.lol, 40 days, 4 features): +11.7 % on fog days and +13.4 % on clear days.
3. Experiment 3 (ablation): visibility and ceiling give 90 % of it; era and season are excluded.
4. Experiment 4 (production source, 27 days): +2.1 %, short of the bar. Not built.
Lesson: a gain that holds on one data source and shrinks to a fifth on the other is not ready to
ship; and every claim here was fixed by a rule written before the run.


### 2026-12-09 — Modularized: `docs/EXPERIMENTS.md`

The three experiment notebooks were replaced by one runner and spec files in `experiments/`. The
runner reproduced experiment 4 and experiment 2 exactly. The resume commands in the checkpoint table
above refer to the removed notebooks; use `databricks bundle run skywatch_experiment -t dev
--var="experiment=<name>"` (a re-run continues from the saved fits).
