# SkyWatch: giving a retrained model a range width (plan, nothing run)

Written 2026-12-30, after the filtered and control retrains (v13, v14) both passed the gate as dry runs. **A proposal for the user's decisions; nothing below is approved or run.**
Related: `docs/M1_RANGE_SHIP_PLAN.md` (how v9 got its width), `docs/M1_UNCERTAINTY_PLAN.md` (the cross-fitting method), `docs/NEXT_PHASES_PLAN.md` track 3.3.

## 1. The problem

- **A width belongs to one model version** (`skywatch.ml.eta_interval`, one row per version). `score_eta` writes a range only for a version that has a row; with no row it writes none and says so.
  The App map tooltip and the briefing fall back to plain ETAs (built and tested in part A). So **promoting v14 today would silently remove the range** from the App and the briefing.
- **v9's width** (2.2765 min, coverage 77.7 % on 3 check days) came from `calibrate_interval`, which uses days the model never saw, judged by ingest time against the model's creation time.
- **That method finds nothing for v14.** `train_eta` trains on **every day except the test day**: the code is `train_pool = pdf[~is_test]` (read from the code, not from the run log). The notebook's own comment says "everything before the test day trains", which
  is wrong for the code. So v14 has seen all days except **one**: 2026-09-01, the gate's held-out day. By ingest time there are no unseen days at all, so `calibrate_interval` would stop with "need more than 3 unseen days".
- **Coverage varies a lot by day.** v9's three check days gave 0.779, 0.705 and 0.833; the earlier experiment showed 0.77 then 0.71 on the newest days. A width from one day, or one era, can miss the others.

## 2. Options

| Option | Data used for the width | Independent check | Cost | Time | What it can honestly claim | Main risk |
|---|---|---|---|---|---|---|
| **A. One held-out day** | the single unseen day, 2026-09-01 (about 20 k rows, one flight pattern) | none (the same day) | 1 to 2 runs | now | a width from one day | high variance; a different day may cover 70 % or 90 %; no check |
| **B. Cross-fitted width (recommended)** | out-of-fold errors from day folds over all usable days except 2026-09-01 (37 days, every era) | **yes: coverage of v14 itself on 2026-09-01**, a day in no fold and not in v14's fit | 2 runs (print, then write) | now | a width for the procedure measured on 37 days, checked on 1 | the final model trained on more days than each fold, so the width is probably a bit conservative (not proven); single-day check |
| **C. Future unseen days** | days that arrive after v14 was built (the next monthly file, or collection windows) | built in | 1 run later | weeks | a clean, independent width | delay; v14 would run without a range meanwhile |
| **D. Inherit v9's 2.2765** | none | none | 0 | now | nothing: it breaks the rule "never a neighbour's width" | untested; v14 has lower error so it is likely conservative, but that is a guess |
| **E. Promote without a range** | none | none | 0 | now | a lower error, no range | the App and briefing lose the range the user confirmed they want |

**Recommendation: B for the width, then C as the verification when new days arrive.** D is not recommended; E is acceptable only as a deliberate, labelled interim.

## 3. The recommended procedure (B)

1. **Pool:** every day except 2026-09-01. Errors are **measured on usable days only** (the 60 s era, `gold_day_quality.usable`, 37 days); the 6 thin days still go into every fold's training, as they did for v14.
2. **Folds:** day folds with `lib.intervals.day_folds` (5 folds, seed 42, year-stratified, as in the M1 uncertainty work). Each fold fits LightGBM on the other days with **v14's own parameters and tree count**
   (read from the registered model), predicts the held-out usable days, and keeps the absolute errors. One seed first; more only if the result is borderline.
3. **Width:** pooled out-of-fold absolute errors, then `lib.intervals.halfwidth` (the ceil((n+1) x 0.8)-th smallest, the same rule as v9). Target coverage 0.80.
4. **Independent check:** apply that width to **v14 itself on 2026-09-01** and report its coverage. This day is in no fold and not in v14's fit.
5. **Report beside the width (no pass or fail):** per-day out-of-fold coverage, coverage by year (to see era drift, since the newest days covered less), the width against v9's 2.2765, and n.
6. **Write one row** to `eta_interval`: `model_version = 14`, the half-width, `target_coverage = 0.80`, `n_errors`, `calibrated_on_days`, `check_days = 2026-09-01`, `check_coverage`, `source = crossfit_calibration` (a new value; the field says how the width was made). **Print-only by default; `write=true` only after the numbers are reviewed**, as with `calibrate_interval`.

### Acceptance rule (written before any run)
The width is used only if **coverage of v14 on 2026-09-01 is at least 70 %** (the same floor the monitor uses). Below that: **no row is written and v14 stays without a range**; the result is recorded as a miss, and option C or a new design is the next step.
The 70 % floor is deliberately looser than the 80 % target, because one day carries so much noise; it guards against a clearly wrong width, it does not certify 80 %. I will say "one check day" next to the number.

## 4. A guard so this cannot happen silently again (code, offline, tested first)

`promote_eta` with `apply=true` refuses unless `eta_interval` has a row for the challenger's version, or the user sets `allow_no_range=true` explicitly (then the promotion is allowed and the range disappears until a width exists). Dry runs (`apply=false`) are unchanged.
Tests first (row present, absent, wrong version, the override, dry run unaffected) with mutation checks on each condition.

## 5. Steps, with ledger cost (run ledger: 3 of 10 used)

| # | Step | Class | Runs | Needs |
|---|---|---|---|---|
| 1 | Build the cross-fit helper in `lib/range_ship.py` (injected fit and predict, pure), the notebook, a job (print-only default), the promotion guard, all with tests and mutation checks | Q0 | 0 | go-ahead to build |
| 2 | Run print-only; compare with the acceptance rule | Q2 (5 fits and one scoring, a few minutes) | 1 | go-ahead |
| 3 | If accepted, `write=true`; read the row back | Q1 | 1 | go-ahead |
| 4 | **Decision (separate):** promote v14? `promote_eta` `apply=true`, then one `score_eta` run so the new version writes ranges, then a briefing run and a look at the App | Q1 each | 2 to 3 | explicit go-ahead; v14 vs v9 evidence is one held-out day |
| 5 | Verification when days arrive that v14 never saw: `replay_coverage` for v14 (n >= 200) | Q1 | 1 | new days |

Steps 2 and 3 are 2 runs; with step 4 that is up to 5 of the 7 remaining in the window, leaving M3 Gate B and the smoothing run (about 2) within the cap of 10.

## 6. Risks and unknowns

- **One check day.** A coverage of 0.70 on one day can hide 0.85 or 0.60 on others. The out-of-fold per-day table is there to show the spread.
- **Era drift.** Newer days covered less before; a width pooled over all years can undercover the newest. The by-year table shows it; the live and replay checks keep watching.
- **Cadence.** Widths are measured on 60 s days; live scoring reports every 15 s. Unverified until a live window runs.
- **Hyper-parameters** come from the registered v14; if they were tuned on all days, the folds are slightly optimistic (the usual cross-fit caveat).
- **Gate evidence for v14** is one held-out day and one seed (see the result log in `NEXT_PHASES_PLAN.md`); a width does not strengthen that.
- **A code comment is wrong** (`train_eta` says "before the test day"). Fixing the comment is safe; changing the code to match would change what models train on and is not proposed.

## 7. Decisions needed from the user

1. Approach: B (cross-fit) with C as verification, or another option.
2. The acceptance rule: a 70 % floor on the single check day (proposed), or stricter.
3. Build now (step 1, offline), here or as a lane?
4. Fix the wrong comment in `train_eta.py` (comment only, no behaviour change)?
5. Promote v14 afterwards: decided separately, after the width exists.

## 8. Decisions (2026-12-30, user)

1. **Approach: B, cross-fitted width, with C (new unseen days) as the later verification.**
2. **Acceptance rule: a 70 % floor** on v14's coverage on the single check day (2026-09-01). Below it no row is written and v14 stays without a range. Frozen now.
3. **Build: as a lane** (a separate session builds step 1 offline on branch `feat/range-width`, from `feat/m1-range-ship`); I review before anything runs.
4. **Comment fix in `train_eta.py`: yes, comment only**, no behaviour change (done by the same lane as its own commit).
5. Promotion of v14 stays a separate decision after the width exists. No workspace run is approved yet (steps 2 and 3 each need a go-ahead and a ledger slot).

## 9. Result log

### 2026-12-30: step 2, print-only run (ledger run 4): ACCEPTED by the frozen rule, nothing written
- Run `198639534454249` (`skywatch_calibrate_crossfit`, write=false), 14:11 to 14:18 UTC, `SUCCESS`. Deployed from a throwaway merge of `feat/gold-usable-days` and `feat/range-width` so that the deploy deleted nothing (0 deleted).
- **v14 half-width 2.009 min** (v9: 2.2765). **Check: v14 on 2026-09-01 covered 85.3 %** (target 80 %, floor 70 %), so the **acceptance rule is met**. One check day: the number says "not clearly wrong on that day", not "80 % in general".
  It is above 80 %, which fits the expectation that the final model (trained on every day) is more accurate than the fold models, so the width is somewhat conservative. Not proven.
- **Not captured:** the per-day and by-year out-of-fold coverage, `n_errors` and the out-of-fold MAE were displayed in the notebook but the API keeps only the exit line. The notebook should put a compact summary in the exit line (a small
  change, then a redeploy) so the write run reports the spread. Nothing has been written to `eta_interval`; v14 is not promoted; `@champion` is still v9.


### 2026-12-31: v14 width WRITTEN (user approved; ledger run 8)
- `skywatch_calibrate_crossfit` with `write=true` (run 857919287284839, `SUCCESS` in 7.2 min): **half-width 2.009 min, check coverage 85.3 % on 2026-09-01, accepted, written**. Read back from `skywatch.ml.eta_interval`: v14 = 2.0093 min, target 0.8, check 0.8529, source `crossfit_calibration`.
- Same numbers as the earlier print-only run (2.009 min, 85.3 %), so the cross-fit is reproducible.
- **Not changed:** aliases (champion still v9, challenger v14), predictions, the App. The promotion guard (`require_range_for_apply`) is now satisfied for v14, which only means a promotion is no longer blocked, not that it is approved.
- **Still open (acceptance step C):** verify v14's range on new unseen days as data arrives; today's check is a single day (2026-09-01).

### 2026-12-31: Decision (user): hold at v9, do not promote v14 now
- Asked "promote or hold" with the facts (v14 test MAE 1.061 vs v9 1.139; width 2.009 min, check coverage 85.3 % on one day; a promotion costs 2 of the 2 remaining runs). The user chose **hold at v9**.
- v14 stays `@challenger`, its width stays stored, the champion and everything the App shows are unchanged. Revisit after the user has seen the redesigned App, with one combined step: promotion (if approved), the freshness fix taking effect, and the first collection window, inside the 2 remaining runs of the window or in the next window (from 2027-01-06 08:00 UTC).
