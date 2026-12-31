# Stale aircraft in Model 1's scoring: verify, then change (2026-12-31)

User decision (2026-12-30): "verify, then change". Verification done below (read-only SQL, no job run, ledger unaffected). The change is built and tested offline; **it takes effect only at the next `score_eta` run, which has not happened.**

## The question
`score_eta` scores each aircraft's **latest** report within `freshness_min` (default 20) minutes of the newest snapshot. An aircraft that stopped reporting 15 minutes ago is still scored as if it were where it was then, and ranks as arriving soon. Earlier evidence: one stale aircraft (`N8139H`) ranked first in the golden run.

## Method (all read-only; one replay day, 2026-12-01, the last day with one snapshot per minute)
Simulated the scoring at **284 scoring times** (every 5 minutes through the day) with exactly the notebook's logic: pick each aircraft's latest report in the last 20 minutes **first**, then filter (`inbound`, not grounded, within 120 nm, speed above 40 kt). Then asked: how old is each scored report, and do those aircraft land at KATL? ("Land" = a row in `gold_touchdowns` for that aircraft within 90 minutes after its last report.)
A first attempt filtered before picking the latest and made just-landed aircraft look stale; it was discarded and redone to match the notebook.

## Findings
- **15,032** aircraft-scorings (about 53 per scoring time). **94.2 %** have a report at the newest snapshot; **5.8 %** are older than 1 minute (mean age of those about 10 min), **4.2 %** older than 5 minutes.
- Report ages are whole minutes on this grid: 0 min 14,063 rows; 1 min 99; 2 min 75; 3 min 59; 4 min 51; 5 min 57; 6 min 54.
- **Stale aircraft almost never land.** Share that land within 90 min of the last report, by age and distance at the report:

| Age of report | <= 25 nm | 25-60 nm | > 60 nm |
|---|---|---|---|
| fresh (<= 1 min) | **56.8 %** (n 3,349) | 25.5 % (5,609) | 16.6 % (5,204) |
| 1 to 3 min | 0 % (31) | 0 % (54) | 0 % (49) |
| 3 to 10 min | 2.5 % (79) | 0 % (122) | 0 % (145) |
| 10 to 20 min | 2.3 % (87) | 0 % (140) | 0 % (163) |

  Of 736 aircraft older than 3 minutes, 4 landed after the scoring time and none had landed before it: they are not "just landed", they are aircraft that **left coverage or never were arrivals**.
- **Effect:** a 20-minute window carries about 5.8 % ghosts (about 3 in 53), which inflate "Inbound now" and can pollute a ranked arrivals list. Within 25 nm, 197 of 3,546 scored aircraft (5.6 %) are stale ghosts.
- **What did not happen:** the aircraft closest to the airport was **never** stale in these 284 scoring times, so on this day the "next landing" by distance was unaffected. The harm is the count and the by-ETA ranking, not a wrong nearest aircraft.

## Decision and change (built offline)
`freshness_min` default **20 → 1** in `src/score_eta.py` (widget and the no-widgets fallback), `resources/skywatch.score.job.yml` and `resources/skywatch.demorefresh.job.yml` (the demo refresh passed 20 explicitly and would otherwise have kept the old behaviour).
Why 1 and not 2: on the evidence a report 2 or more minutes old is a ghost (0 of 134 land), and the live poller samples every 15 seconds, so a real aircraft has several reports inside a minute.
Left alone on purpose: `score_irregularities.py` keeps its own 20-minute window (it decides which Model 3 flags are current; a separate question); `serving_staging/` is the staging bundle.
Tests: `tests/test_score_freshness.py` (4) pin the notebook default, its fallback, both dev jobs, and that the window is applied to the newest snapshot **after** each aircraft's latest row is picked; 5 deliberate breakages, all caught (one of my own pins had a wrong pattern and passed vacuously until fixed). Suite 389 on this branch, `ruff` clean.

## Caveats (not claimed)
- **One replay day**, 2026-12-01. The live poller has not run since then, so the live cadence is **unverified**; the choice of 1 minute rests on the 15-second polling setting, not on live data.
- "Lands" depends on `gold_touchdowns` detection; a missed touchdown would count a real arrival as a ghost. The fresh near-airport rate (56.8 %) shows detection is not empty, not that it is perfect.
- This shows the ghosts exist and are removed; it does **not** show Model 1's accuracy changes (the model's training and test days are unaffected).
- Possible downside: in a live window, a real aircraft with two missed reports would be dropped from one run (it returns at the next). Watch the first live run: compare "Inbound now" with the earlier level.

## Next
It takes effect with the next `score_eta` run: the first weekly collection window, or the demo refresh. Needs a ledger slot if run alone; no extra run is needed if it rides with the collection window. The change must be **deployed** (it changes job parameters) from a throwaway merge that contains every deployed resource.
