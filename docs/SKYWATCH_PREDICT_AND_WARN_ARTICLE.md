# My Model Said "13 Minutes". Now It Says How Sure It Is.

*At a Databricks Builders event, the advice was: build something that predicts, and also tells you before something happens. This is the first half, and an honest account of how far I got.*

<!-- Draft. Not for publishing before the open points at the end are settled. -->

---

At Databricks Builder Launchpad 2.0, Databricks field engineers gave one piece of advice to builders: don't just build a model that predicts. Build something that also **notifies you before something happens**.

That fit a project I already had. SkyWatch is an arrival manager for Atlanta (KATL), built on Databricks Free Edition. Its Model 1 predicts how many minutes a landing aircraft has left. It is a demo of a business case, not a product, and Databricks has not endorsed it in any way.

A prediction without a doubt attached is hard to act on. "13 minutes" invites trust it has not earned. So this post is about what I changed since the last one: the number now carries a range.

## What is new since the last post

In the data post I tested three ways to build a range, with the pass rule written before the run. The simplest won: one constant half-width, about **2.0 minutes**, giving about **80 % coverage** in the experiment. <!-- source: docs/M1_UNCERTAINTY_PLAN.md, "Step 3 result" (PR #74) -->

One catch. That 2.0 came from a model trained on a 30-day pool, not from the model that is live. A half-width belongs to one model version. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, section 2, fact 1 -->

So I calibrated the live champion (model v9) on its own errors, on days it had never trained on. Its stored half-width is **2.2765 minutes**. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 2 done" (2.276538) -->

The test came next. On three newer check days, the range covered **77.7 %** of the true landing times, against a target of 80 %. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 2 result" -->

That is close, but it is below the target. I am reporting it as it is.

## The warning sign I did not expect

The experiment had already shown a pattern. Coverage fell on the newest days: **0.77, then 0.71**. <!-- source: docs/M1_UNCERTAINTY_PLAN.md, "Step 3 result" --> A range calibrated on the past under-covers the future.

That is why this belongs under "predict and warn". A range that quietly stops being right is worse than no range. The system has to notice that on its own.

## What actually ran on Databricks

Only this, so far:

- The range columns were deployed to the scoring job, and I ran it once and read the result back from the tables. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 3 done" -->
- The half-width for v9 is stored in its own table, so a model version never borrows another version's width. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 2 done" -->

That is the whole list of claims.

## What is still missing

I would rather say this plainly than let the title do the work.

- **The range is not in the App yet.** The map tooltip ("13 min (11–16)") and the briefing wording are built and tested, but not deployed. I have not seen them on the workspace. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 4, part A" -->
- **The chat tools do not return the range yet.** They need a new 46-question test run first. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 4, part B" -->
- **No live check has run.** The coverage check in the monitor and the replay check are built, not run. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 5" and "Step 5b" -->
- **So nothing warns me yet.** The second half of the advice, the notification, does not exist as a working thing. I will not call it done.
- **Small samples.** Check days share flights, so rows are not independent. Treat 77.7 % as one reading, not a benchmark. <!-- source: docs/M1_RANGE_SHIP_PLAN.md, "Step 2 result" -->

[SCREENSHOT: map tooltip with range — only after the App is restarted and the range is visible. If it is not, delete this line.]

## What I would tell someone doing this

1. **A range needs its own model version.** A width from one model does not transfer to another.
2. **Check the range on days the model has not seen.** Otherwise the coverage number flatters you.
3. **Expect it to go stale.** Plan the check before you plan the display.
4. **Say which parts ran.** "Built" and "working" are different words.

## What's next

Show the range in the App, run the coverage checks on the workspace, and then build the alert that warns before the range stops being right. [One line on the next post, only if the later work has results.]

If you ship a prediction, how do you tell users how wrong it can be, and what tells you when that statement is no longer true?

---

*Built on Databricks Free Edition. SkyWatch is a demo project, not for operational use, and not endorsed by Databricks. Data: ADS-B Exchange sample archive (non-commercial license). Numbers come from a few held-out days of one source.*

**Repo:** https://github.com/ChiragVenkateshaiah/skywatch

#Databricks #MachineLearning #MLOps #DataEngineering

---

## Open points for the author

1. ~~**Event name**~~ Done 2026-12-30: "Databricks Builder Launchpad 2.0", as given by the author (not in the repo docs).
2. ~~**Repo link**~~ Done 2026-12-30: https://github.com/ChiragVenkateshaiah/skywatch, as given by the author. **Check before publishing that the repository is public**; a post that links a private repo gives readers a dead link.
3. **Screenshot:** needs the App restarted and the range visible, then stopped again. Per `docs/roadmap_fde.md` M0. If it is not done, delete the placeholder and the "13 min (11–16)" mention is still labelled "built, not deployed".
4. **Example numbers disagree in the docs.** `M1_RANGE_SHIP_PLAN.md` section 1 writes "13 min (11–15)"; its Step 4 part A (the actual `eta_text`, half-up rounding) writes "13 min (11–16)". With a 2.2765 half-width, 13 gives 10.72 to 15.28, which would round to 11–15. I used 11–16 as the format example only. Check against the real tooltip before publishing.
5. **LinkedIn:** you type `@Databricks` yourself. Put the Databricks logo (`docs/media/brand/databricks-primary-lockup-full-color-white.svg`) on the thumbnail; the post must not suggest endorsement.
6. **"Databricks field engineers":** `roadmap_fde.md` says "FDEs". I wrote it out. Confirm the wording is right for what was said. No person is named.
7. **Newest-days coverage (0.77, 0.71)** comes from the PR #74 experiment, not from v9. v9's own three check days were 0.779, 0.705, 0.833, so I wrote the pooled 77.7 % only.
8. **Merge order:** per M0, PRs #73 → #74 → #75 and the `feat/m1-range-ship` PR come first. The post says "shipped" only for the scoring job columns.
9. **Length:** the body is about 770 words including headings and footer, a little over the 700 target. Cut "What I would tell someone doing this" to get under.
10. **M2 and M3** are not claimed. The `feat/m2-genie-desk` and `feat/m3-warning` branches were not readable here, so the "next" line is a placeholder.

## Sources

| Claim | File |
|---|---|
| Constant half-width about 2.0 min, about 80 % coverage (PR #74) | `docs/M1_UNCERTAINTY_PLAN.md`, "Step 3 result" |
| Coverage 0.77 then 0.71 on the newest days | `docs/M1_UNCERTAINTY_PLAN.md`, "Step 3 result"; `docs/M1_RANGE_SHIP_PLAN.md` section 2, fact 3 |
| The 2.0 came from a different model | `docs/M1_RANGE_SHIP_PLAN.md`, section 2, fact 1 |
| v9 half-width 2.2765 min (2.276538) | `docs/M1_RANGE_SHIP_PLAN.md`, "Step 2 done"; "Step 3 done" |
| Check coverage 77.7 % vs target 80 % | `docs/M1_RANGE_SHIP_PLAN.md`, "Step 2 result" |
| Range columns deployed to scoring job, read back once | `docs/M1_RANGE_SHIP_PLAN.md`, "Step 3 done" |
| App and briefing range: built, not deployed | `docs/M1_RANGE_SHIP_PLAN.md`, "Step 4, part A" |
| Chat tools: built, needs 46-item run | `docs/M1_RANGE_SHIP_PLAN.md`, "Step 4, part B" |
| Live and replay coverage checks: built, not run | `docs/M1_RANGE_SHIP_PLAN.md`, "Step 5", "Step 5b" |
| The advice and the demo framing | `docs/roadmap_fde.md`, sections 1 and 5 |
