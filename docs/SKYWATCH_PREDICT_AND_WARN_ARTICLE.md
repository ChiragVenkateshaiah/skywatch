# My Model Said "13 Minutes". Now It Says How Sure It Is.

*At a Databricks Builders event, the advice was: build something that predicts, and also tells you before something happens. This is an honest account of how far I got on both halves.*

<!-- Draft v2 (2026-12-31), updated to what ran since v1. Not for publishing before the open points at the end are settled. -->

---

At Databricks Builder Launchpad 2.0, Databricks field engineers gave one piece of advice to builders: don't just build a model that predicts. Build something that also **notifies you before something happens**.

That fit a project I already had. SkyWatch is an arrival manager for Atlanta (KATL), built on Databricks Free Edition. Its Model 1 predicts how many minutes a landing aircraft has left. It is a demo of a business case, not a product, and Databricks has not endorsed it in any way.

A prediction without a doubt attached is hard to act on. "13 minutes" invites trust it has not earned. So the number now carries a range.

## The range

In an earlier experiment I tested three ways to build a range, with the pass rule written before the run. The simplest won: one constant half-width. <!-- source: docs/M1_UNCERTAINTY_PLAN.md, "Step 3 result" (PR #74) --> One catch: that width came from a model trained on a 30-day pool, not from the model that is live. A half-width belongs to one model version. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, section 2, fact 1 -->

So I calibrated the live champion (v9) on its own errors, on days it had never trained on: **2.2765 minutes**, stored per model version so a version never borrows another's width. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 2 done" -->

Then the test, with a target of 80 % coverage and a floor of 70 %. Replayed on the three newest days the model had not seen (72,742 predictions), the range held **77.7 %** of true landing times: 0.779, 0.705 and 0.833, day by day. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 2 result" and the replay check -->

That is below the target. I am reporting it as it is. And it is a replay of old days, labelled as one, not live traffic.

The range is now on the map and in the ops briefing, written as "13 min (11–15)". I checked it on the deployed App. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 4, part A"; AUTHOR TO RE-CONFIRM, see open point 3 -->

## Two things that did not go to plan

**The chat.** I tried to give the chat assistant the range too. Before running, I wrote the bar: at least 43 of 44 questions in each of three runs. Two sets of runs missed it by one point (42 of 44 in one run). The failures were a flaky pair of documentation questions and one question that exposed a stale-data quirk in my own test, not the range. I reverted the change and parked it. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 4, part B" --> The bar was set to catch exactly this, so I kept it.

**Newer retrains.** Retraining on current data gave a better model on the same test day: error 1.061 minutes against 1.139 for the live one. I did not promote it. Its own cross-fitted range, 2.009 minutes, covered 85.3 % on a single check day, which is one day. <!-- source: docs/RANGE_WIDTH_PLAN.md; docs/RUN_LEDGER.md runs 3, 4, 8 -->

## The second half: warning before it happens

The warning compares Model 2's forecast with a capacity I supply. It fires when at least 2 of the next 4 quarter-hours are forecast above capacity. The capacity I used, 90 landings an hour, is an assumption, not a published figure. SkyWatch has no gate or crew data, so it says nothing about how many people are needed. <!-- source: docs/M3_WARNING_PLAN.md -->

What actually ran: on replayed overload data (labelled as such, in separate test tables), a Databricks SQL alert evaluated every 5 minutes and **sent one email at its first evaluation, as designed**. A quiet replay sent none. <!-- source: docs/M3_WARNING_PLAN.md, "Gate B result" -->

What did not: I had also planned a reminder at 30 minutes. It never arrived. I do not know why, so I dropped the reminder and recorded the test as a miss against the bar I had set.

So there is a working notification path and a rule, but **no schedule is switched on and no real traffic has been warned about**.

## What I would tell someone doing this

1. **A range belongs to one model version.** A width from one model does not transfer to another.
2. **Check it on days the model has not seen.** Otherwise the coverage number flatters you.
3. **Write the bar before the run.** It is the only reason a miss means something.
4. **Say which parts ran.** "Built" and "working" are different words.

If you ship a prediction, how do you tell users how wrong it can be, and what tells you when that statement is no longer true?

---

*Built on Databricks Free Edition. SkyWatch is a demo project, not for operational use, and not endorsed by Databricks. Data: ADS-B Exchange sample archive (non-commercial license). Numbers come from a few held-out days of one source.*

**Repo:** https://github.com/ChiragVenkateshaiah/skywatch

#Databricks #MachineLearning #MLOps #DataEngineering

---

## Open points for the author

1. ~~Event name~~ and ~~repo link~~: done 2026-12-30. **Repo is public (checked 2026-12-31 through the GitHub API).** But the code this post describes (range, App, warning) lives on feature branches, **not on `main`**. A reader following the link would not find it. **Merge before publishing**, which needs your go-ahead for the pull requests (none are open).
2. **Screenshot:** a screenshot of the deployed map tooltip with the range ("13 min (11–15)") is still needed from the real App. I cannot see the deployed App from here. If it is not taken, delete this line and keep the text claim only after point 3.
3. **Re-confirm "I checked it on the deployed App".** You confirmed the range in the App earlier; since then the App was redeployed with the redesign (v2 pages) and stopped, and **nobody has seen that version yet**. Check the range still shows before the claim stays.
4. ~~Example numbers disagree~~ **Settled 2026-12-31** from the real formatter (`lib/range_text.eta_text`): 13.0 with the 2.2765 half-width prints **"13 min (11–15)"**; "11–16" only appears for 13.4. The post uses 11–15.
5. **LinkedIn:** you type `@Databricks` yourself. Put the Databricks logo (`docs/media/brand/databricks-primary-lockup-full-color-white.svg`) on the thumbnail; the post must not suggest endorsement.
6. **"Databricks field engineers":** `roadmap_fde.md` says "FDEs". I wrote it out. Confirm the wording is right for what was said. No person is named.
7. **Numbers to re-check against the docs before posting:** 77.7 % pooled (0.779, 0.705, 0.833) and 72,742 rows; v14 error 1.061 vs 1.139 and its 2.009 minutes / 85.3 % on one day; the chat bar "43 of 44 in each of three runs" and the 42 of 44 miss; the warning rule (2 of the next 4 bins) and the one email at the first evaluation.
8. **Names and claims left out on purpose:** no staff, crew or gate numbers (SkyWatch has none); no claim that the warning works on real traffic (Gate C needs about 7 days of real forecast runs and has no data yet); no claim that v14 is better in production (not promoted).
9. **Length:** the body is about **780 words** (excluding comments), about the same as v1's 770 and above a 700 target. Cutting "What I would tell someone doing this" (about 90 words) brings it to about 690.

## Sources

| Claim | File |
|---|---|
| Constant half-width won the range experiment (PR #74) | `docs/M1_UNCERTAINTY_PLAN.md`, "Step 3 result" |
| The first width came from a different model | `docs/M1_RANGE_SHIP_PLAN.md`, section 2, fact 1 |
| v9 half-width 2.2765 min, stored per version | `docs/M1_RANGE_SHIP_PLAN.md`, "Step 2 done"; "Step 3 done" |
| 77.7 % coverage on 72,742 replayed rows (0.779, 0.705, 0.833) | `docs/M1_RANGE_SHIP_PLAN.md`, "Step 2 result" and the replay check |
| Range on the map and in the briefing | `docs/M1_RANGE_SHIP_PLAN.md`, "Step 4, part A" |
| Chat range tried, missed the bar by one point, reverted and parked | `docs/M1_RANGE_SHIP_PLAN.md`, "Step 4, part B" |
| v14 error 1.061 vs 1.139; 2.009 min and 85.3 % on one day; not promoted | `docs/RANGE_WIDTH_PLAN.md`; `docs/RUN_LEDGER.md` (runs 3, 4, 8) |
| Warning rule, assumed 90 an hour, no gate or crew data | `docs/M3_WARNING_PLAN.md`, sections 3 and 7 |
| One email at the first evaluation; the reminder never arrived; dropped | `docs/M3_WARNING_PLAN.md`, "Gate B result" and the 2026-12-31 decision |
| The advice and the demo framing | `docs/roadmap_fde.md`, sections 1 and 5 |

*(The docs named above live on different feature branches; see `docs/MERGE_PLAN.md` for which.)*
