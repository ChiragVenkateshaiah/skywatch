# More Data Didn't Make My Model Smarter (Much). Here's How I Know.

*I loaded 17 more months of flight-transponder history, one day from each month, into a free-tier Databricks workspace, wrote the pass rule before the run, and the result passed by the thinnest margin the rule allowed. That margin is the interesting part.*

**44 days of data · 38 usable · 9 fits in about 2 minutes · +2.30 % against a 2.0 % bar · a range of ±2.0 min**

---

My time-to-touchdown model for Atlanta (KATL) predicts how many minutes a landing aircraft has left, from live ADS-B data. Its typical error is a little over a minute. When I showed it around, one comment kept coming back: *"It isn't smarter because you trained it on too little data."*

I believed that too. The model had learned from 27 days, the first of each month for about two and a half years. So I made a plan: load far more history, retrain, and finally see the model get intelligent.

This is what happened. It is mostly a story about the checks I had to put in place before the data could tell me anything honest.

## First, a wrong assumption

I had told myself that storage on Databricks Free Edition was unlimited, so the only problem was that I had not loaded enough. When I looked, the sources disagreed and there was no published quota to point to. The real limits were different:

- **What the archive offers.** The ADS-B Exchange sample archive has one day per month: the 1st. "More days per month" was not possible from that source. The most I could add was the 17 months from January 2023 to May 2024 that I had never requested.
- **Compute quota.** It is unpublished, so every heavy step has to be cheap, resumable, and done in small phases.

## Getting the data without burning the quota

A single raw snapshot is a global file of several megabytes, and only about 1 % of it is near Atlanta. Downloading that on serverless compute would waste the quota. So the download runs on my own machine. A script reads each snapshot, keeps only the aircraft within 100 nautical miles of KATL, writes a small file, and never saves the raw data.

I did it in two steps, because I did not want to spend six hours finding out the old data was bad:

1. **One test day first**, 2023-06-01: 1,440 files at a 60-second cadence, 35 minutes.
2. **Then the other 16 days**: 23,040 files in 6.5 hours, with 0 missing and 0 errors. All 17 days together are 1.65 GB on disk.

## Not every day is good data

While planning the load, I looked at my existing 27 days properly for the first time. Six of them looked different. They had been collected at a 180-second cadence instead of 60 seconds:

| | Dense days | Thin days |
|---|---|---|
| Training rows per day | 18,699 to 27,759 | 3,510 to 4,662 |
| Landings confirmed | 98.6 % to 99.8 % | 53.9 % to 61.7 % |

My earlier weather experiment had quietly included those six days in its training pool. Nothing flagged them, because nothing was checking.

So I wrote the check as a tested function, before loading anything else:

```python
MIN_TRAINING_ROWS = 16_500
MIN_CONFIRMED_SHARE = 0.95

# a day is THIN if it has too few training rows, or too few confirmed touchdowns;
# integer comparison, so 94.9 % can never round up to a pass
thin = training_rows < MIN_TRAINING_ROWS or confirmed * 10_000 < touchdowns * 9_500
```

The two groups were so far apart that no day sat near either threshold. That is exactly what I wanted from a gate: it should not depend on a judgment call at the edge. Twelve unit tests cover the boundaries, and when I broke the code in three ways on purpose, each break made a test fail.

## The load, and one lesson from the watermark

After the test day passed (24,688 rows, 99.5 % confirmed), I uploaded the 16 days and checked the file count in the Volume: 1,440 files for every one of the 17 days, none short. Then Bronze, Silver and Gold ran in a few minutes.

One detail cost me an earlier session and is worth repeating. My Silver stream has a 15-minute watermark. A normal incremental refresh drops old days as "late". After a historical load, Silver needs a full refresh on its own, which is cheap.

The result: **44 days in the tables, 38 usable, 6 thin.** All 16 new days passed the gate. The three layers together are about 0.88 GB, well inside the few-GB budget I set for a demo.

## The test I almost ran wrong

Now the question: does a bigger training pool help? My first design was simple. Arm A trains on today's 27 days, arm D trains on all the usable days, and both are tested on 8 held-out days.

While writing the spec, I saw that it was biased. The held-out days must be outside both pools. That forced them to come from the new 2023 and 2024 days. Then arm D would contain days from the same period as the test days, and arm A would contain none. D could win because of the period, not because of the volume. It would also be only 1.33 times bigger than A, not the 1.6 times I had been telling myself.

I replaced it with a real learning curve:

- 8 held-out days, two per year, chosen with a fixed seed
- training pools of 10, 20 and 30 days, nested, each with the same year mix
- the same 18 features, the same hyper-parameters, 3 seeds
- the rule, written down first: **data is a limit only if the 30-day model beats the 20-day model by at least 2 % on average and wins on at least 6 of the 8 days**

I committed that spec before the first fit.

## The result

The whole run was 9 fits and took about two minutes (2 min 8 s of run time on the job page).

| Training days | Mean error (minutes) |
|---|---|
| 10 | 1.3634 |
| 20 | 1.3714 |
| 30 | 1.3413 |

Thirty days beat twenty by **+2.30 %** and won on **6 of 8** days. The bar was 2.0 % and 6 of 8. The rule says: confirmed.

I did not celebrate, and here is why:

- **The curve is not smooth.** Twenty days were not better than ten (−0.17 %). The gain only appears at thirty.
- **One day carries it.** 2024-08-01 improved by 9.3 %. Take it out, and the other seven days average about +1.3 %, below the bar.
- **Six wins in eight is not rare.** By luck alone it has a 14.5 % chance.
- **The newest days are the worst.** The error on October and November 2026 is the highest of the eight, which points to drift over time and not only to data volume.

My conclusion is the unglamorous one. More days of this kind help the model a little at best. I stopped downloading. The pre-registered rule gave me a pass, and the honest reading of the pass is "barely".

## So I changed the question: how wrong can it be?

If more data won't make the number smarter, the number can at least be honest about its error. A controller does not need "13.2 minutes". They need "13 minutes, give or take 2". I tested three ways to build that range, with the pass rule written before any fit:

- **N:** one constant half-width.
- **C:** a different half-width for each band of predicted minutes.
- **Q:** quantile models.

To use every day well, I cross-fitted: five folds of six days, so all 30 days give out-of-sample errors, and the final model trains on all 30.

The result was plain. All three reached about 80 % coverage. The fancier methods did not help: C was only 3.5 % narrower than the constant range, short of the 10 % bar on every single day, and Q was wider. So the rule shipped the simplest option, **the prediction ± 2.0 minutes**, right about 81 % of the time on the held-out days.

It came with a warning. Coverage fell on the newest days, to 0.77 and then 0.71. A range calibrated on the past undercovers the future, so any shipped range needs a live coverage check in the monitor.

## A small bug that made me smile

During the 6.5-hour download I kept asking, "is it still running?" My check, `pgrep -f "fs cp"`, kept answering "yes" long after the upload had finished. The reason: `pgrep -f` matches full command lines, and my own check command contained the same words. It was finding itself. I had to look at the process list and the log to see the truth. A monitor that cannot tell itself from its target says "all good" forever.

## What I'd tell someone doing this

1. **Check the data before you add more of it.** Six of my first 27 days were not what I thought they were.
2. **Run the cheap test before the expensive one.** One day, then sixteen.
3. **Write the pass rule before the run.** I only trusted a result that sat exactly on the line because the line was fixed in advance.
4. **Read the shape, not only the verdict.** A passing test with a bumpy curve and one carrying day is a weak pass.
5. **Look for the flaw in the design before you run it.** I found the period bias while writing the spec, which cost nothing.
6. **A simple answer is a result.** The constant range won, and that is worth knowing.

## What's next

The range needs to reach the app and the briefing, together with a live coverage check that warns when the error drifts. After that I want to put guardrails around an experiment agent that proposes tests: it may only suggest new model arms inside frozen templates, and code, not the language model, decides every verdict.

If you have loaded more data into a model lately, I would like to know how you checked that it helped. What was your pass rule, and did you write it before the run?

---

*Data: ADS-B Exchange sample archive (non-commercial license). SkyWatch is a demo project and is not for operational use. All numbers come from held-out days of one source, three seeds, and an 8-day test set, so treat them as a small, honest experiment, not a benchmark.*
