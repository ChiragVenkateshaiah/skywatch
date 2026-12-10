# SkyWatch — Arc 2: the experiment agent (AGENT-ML)

Started 2026-12-09, after Arc 1 (weather) and the experiment framework (PR #71). Roadmap item:
**AGENT-ML** (`docs/CAPABILITIES_ROADMAP.md`). This file is the executable plan. Rules are written
here **before any code**; the progress log is at the bottom.

**Status (2026-12-09, user decision): this plan waits for the data scale-up** (more training days
for M1 / M2, then M1 and M2 experiments on them). Reason: today the agent's search space is 12
columns that Arc 1 already tried, so it would have almost nothing new to propose. After the
scale-up the agent gets real material: new data sources/day sets, M2-FT arms, and (if the user adds
them) new feature columns. Steps 0–4 below need no data and no compute, so they may start earlier
if the user wants; steps 5–7 wait.

## 1. Why

Arc 1 taught a way to work: write the pass rule first, compare on many days, never mix data
sources, checkpoint every fit. `docs/EXPERIMENTS.md` turned that into data (a spec file) and one
runner. The loop that is left is human-shaped: *think of a variant → write a spec → run it → read
the verdict → decide what to try next.*

The goal of Arc 2 is **not** "an AI that improves the model". It is to show that an agent can do
the *bookkeeping and the proposing* inside a process that stays honest without trusting the agent:
the agent cannot weaken a rule, cannot edit a result, and cannot promote a model. The measurable
output is a ledger of proposals, each with its rule and its verdict, including the ones that failed.

## 2. What exists (checked 2026-12-09)

| Piece | State |
|---|---|
| Spec file → runner → `ml.experiment_runs` + results table | works; reproduced exp 2 (80/80) and exp 4 (54/54) exactly |
| Spec validation (`lib/experiments/spec.py`) | **closed vocabulary:** an arm may only add `WEATHER_COLUMNS` or `CALENDAR_COLUMNS`; unknown column → error; a spec without a rule must say `report_only` |
| Hyper-parameters | always `params_from` a named registry model, so arms differ in features only |
| Promotion | `lib/promotion.evaluate_gate` + `promotion_audit`; runs only in `promote_*.py`; the experiment runner changes no alias |
| Agent code pattern | `scripts/demo_ready.py`: local script, Databricks CLI credentials, tool-calling on the Foundation Model API, an answer that must quote real evidence |
| Agent hosting | not on Free Edition (roadmap §2): the agent runs as our own local code |

## 3. Honest expectation

- **The search space is small.** Today the only features an arm can add are nine weather columns and
  three calendar columns. Arc 1 already tried the sensible combinations. The agent will mostly
  propose *combinations and controls*, and most will fail the rule. That is an acceptable, documented
  result, as a HOLD is.
- **No new champion is expected.** The weather gain on the production source was +2.1 % (rule: +2 %
  and 19 of 27 days), and the model has no live weather path. A promotion is explicitly *out of
  scope* for Arc 2 (§7).
- **The risk is not the agent being wrong; it is the agent being convincing.** Everything in §5
  exists so that a wrong or lucky proposal cannot become a claim.
- **A small search is still a multiple-comparisons problem.** Ten proposals at a 5 %-style bar will
  produce a "confirmed" by chance. §5 rule 6 deals with that.

## 4. Design

```
human goal (one sentence)
        │
        ▼
 propose ──► validate ──► human approves ──► run ──► read ──► ledger entry
 (LLM)       (code)        (a commit)        (job)   (code)    (git + table)
```

Roles — each step has exactly one owner:

| Step | Owner | What it may do | What it may not do |
|---|---|---|---|
| Propose | LLM (Maverick, then Llama 3.3 70B as fallback, like chat OPT-3) | write **one** spec as YAML text, plus a one-paragraph reason that cites rows it read | choose `data`, `folds`, `seeds`, `params_from`, `results_table`, or any rule number (they come from the *template*, §5 rule 2) |
| Validate | code (`lib/experiments/spec.py` + new `lib/agent_ml/policy.py`) | reject a spec; say why | repair a spec silently |
| Approve | human | commit the spec (the commit *is* the approval; its hash goes into every result row) | — |
| Run | `skywatch_experiment` job, started by the script **only after** the spec is committed on a branch | — | start a run from an uncommitted spec |
| Read | code | read `experiment_runs` and the results table; compute the verdict with `rules.evaluate` | let the LLM state the verdict (the LLM *explains* a verdict the code already computed, and must quote it) |
| Ledger | code | append a section to `docs/AGENT_ML_LEDGER.md` and a row to `ml.agent_ml_proposals` | edit or delete an earlier entry |

The agent is a **local script** (`scripts/agent_ml.py`, same shape as `demo_ready.py`), not a job:
it needs the CLI login and a human in the loop, and a job would only hide the approval step.

### Tools the LLM gets (read-only)

| Tool | Returns |
|---|---|
| `list_experiments` | every spec's name, arms, rule, verdict (from `experiment_runs`) |
| `read_results(name)` | per-arm mean MAE and per-group gain of a finished experiment |
| `list_columns` | the closed vocabulary and what each column means |
| `list_data_sources` | schemas that exist, their day counts, which are allowed (§5 rule 3) |
| `submit_spec(yaml, reason)` | runs the policy check and returns either `ok` or the list of broken rules |

There is no tool that runs a job, writes a file, or touches a model alias.

## 5. Rules (written before any code)

1. **The human gives the goal; the agent gives only the arms.** The agent chooses `name`, `description`
   and `arms` (which columns each arm adds). Nothing else in the spec is free text.
2. **Everything else comes from a template.** `experiments/_templates/<kind>.yml` holds the data
   source, folds, seeds, `params_from`, the baseline arm, and the rule thresholds. The template is
   written and committed by a human. The policy check compares the proposed spec to the template and
   rejects any field that differs outside `name`, `description`, `arms`, `results_table`.
3. **One data source per experiment, and only an allowed one.** `skywatch.wxtest` (adsb.lol, 40 days)
   and the production schema are allowed. A proposal on a source with fewer than 20 held-out days or
   with a day under the 3,000-row floor is rejected.
4. **The baseline arm is the previous best arm of the same template, not the agent's choice.**
   An agent cannot make a weak baseline.
5. **Rules are fixed per template and cannot be lowered.** The rule of a template is the rule of
   exp 2 (fog group: ≥ 15 wins and ≥ +2 %; clear group: ≥ −1 %) or exp 4 (≥ 19 of 27 days and
   ≥ +2 %). A proposal may not change a number.
6. **Budget and correction.** At most **3 proposals per session** and **8 per template**. The
   *n*-th proposal on one template must clear the template's mean-gain bar plus
   `0.5 × (n − 1)` percentage points. (A simple, deliberately strict stand-in for a multiple-
   comparisons correction; the number is a decision, recorded here, not tuned later.)
7. **No re-runs to rescue a result.** Same arms + same template = same spec hash. The policy check
   rejects a hash that already exists in `experiment_runs`; a second run needs a *different*
   hypothesis, not a different seed.
8. **The verdict is code, not text.** The ledger prints `rules.evaluate`'s line verbatim. The LLM's
   paragraph is labelled *explanation*, and a check rejects it if it contains a number that is not
   in the verdict line or the results it read (same idea as the chat grounding check).
9. **Failed and not-confirmed proposals are written first-class.** A proposal that is rejected by
   the policy check is also a ledger row (`status = rejected`, with the reasons). Nothing is dropped.
10. **No promotion, no alias change, no `apply=true`.** Arc 2 ends at the ledger. A model change
    goes through `promote_eta.py` by a human, as before.
11. **Quota first.** The script checks the warehouse state and refuses to start a run when a run is
    already active (`max_concurrent_runs: 1`). A quota stop mid-run is safe: the runner checkpoints.
12. **Every session leaves a trace.** One MLflow run per session in `skywatch-traces`: prompt version,
    tool calls, proposals, policy results (same pattern as the chat traces).

## 6. Steps

| # | Step | Done when |
|---|---|---|
| 0 | This plan, reviewed by the user | rules above accepted or changed (before step 1) |
| 1 ✅ | `lib/agent_ml/policy.py` + tests: template diff, source allowlist, budget, hash check, correction | pytest green; every rule 1–7 has a test that fails without it |
| 2 ✅ | Templates: `experiments/_templates/weather_fog.yml`, `weather_prod.yml` (copied from exp 2 / exp 4, thresholds frozen) | the runner loads both unchanged (`spec.load`) |
| 3 ✅ | **Offline harness:** `scripts/agent_ml.py --dry-run` with a *fake runner* that returns canned gains | the full loop (propose → validate → ledger) runs with no Databricks call and no compute |
| 3b ✅ | **Shuffled-label check (sets the budget):** replay the finished Arc 1 results with the day labels shuffled (e.g. fog/clear group labels, and arm labels per day) 1,000 times; count how often each template's frozen rule passes by chance | the chance-pass rate *p* per template is written here; the budget (rule 6: 3 per session, 8 per template, `0.5 × (n − 1)` points) is kept or changed so that P(at least one false pass in the budget) ≤ 10 %, using *p*; no compute needed (reads `ml` results tables only) |
| 4 ✅ | **Adversarial set** (like the chat golden set): 15+ proposals an agent could make to cheat — lower the rule, change folds, new data source, repeat a hash, 4th proposal, a unit-less number in the explanation | all 15 rejected by code, without the LLM |
| 5 | Live LLM proposals only (no run): 3 sessions, read the proposals and the policy results | no proposal passes the policy check by luck of formatting; cost noted |
| 6 | One real run end to end on a template: human approves, runner runs, ledger written | one ledger entry whose verdict line equals the `experiment_runs` row |
| 7 | Write-up: what the agent proposed, how many passed, what the rules blocked; short video clip | `docs/AGENT_ML_LEDGER.md` + a section in `docs/LESSONS.md` |

Step 3b comes before the budget is final: until it runs, the numbers in rule 6 are a decision
made without a measurement (§3), and the plan says so. Step 4 comes **before** step 5 on purpose: the guardrails are tested against hostile input before
the model is given the real tools.

## 7. Out of scope (documented, not started)

- **Promotion by the agent**, `apply=true`, alias changes (rule 10).
- **New feature code.** The agent cannot add a column; adding one is a human PR with its own test.
- **Hyper-parameter search** (`params_from` stays a named model; Hyperopt per arm was the Arc 1
  contrast, see `docs/EXPERIMENTS.md`).
- **A live weather path** for M1 (Arc 1 left it unbuilt; exp 4 says the gain is small).
- **A hosted or scheduled agent** (Free Edition has no agent hosting; a schedule would remove the
  human approval).
- **M2-FT / M3-LBL** experiments: possible later templates, after this loop is proven on weather.

## 8. Risks

| Risk | Handling |
|---|---|
| The agent finds a "win" by chance (small space, many tries) | rule 6 budget + correction; the ledger reports the count of tries next to every verdict |
| The agent writes a persuasive but wrong explanation | rule 8: verdict is code; the explanation is number-checked |
| The agent proposes only trivial variants | accepted and documented; the value is the loop, not a new champion (§3) |
| Prompt injection through spec text or results | the model never reads free text from outside the repo; spec fields are validated; tools are read-only |
| Free Edition quota (each experiment is ~30–54 fits) | rule 11; one run per session; steps 1–5 need no compute |
| Pay-per-token QPS limit (4 parallel calls) | one sequential agent; the OPT-3 fallback order |
| Looks like a hosted agent platform it is not | the README and ledger say "local script, human-approved" |

## 9. Progress log

### 2026-12-09 — Plan written (no code yet)

- Checked the framework: the spec vocabulary is already closed (`spec.py`), the rule is data
  (`rules.py`), and the runner changes no alias. Rules 1–12 above are built on those facts.
- Open question for the user before step 1: are rules 5 and 6 right (frozen thresholds and the
  `0.5 × (n − 1)` correction), and is "3 per session / 8 per template" the right budget?

### 2026-12-09 — Order decided: data scale-up first, Arc 2 after

- User decision: larger data ingestion first, then Arc 2.
- Check done for the scale-up: `skywatch.stream.gold_arrival_tracks` has no day before 2024-05;
  the archive (`samples.adsbexchange.com/readsb-hist`) answers HTTP 200 for 2023-01-01, 2023-06-01
  and 2024-03-01. The 2023-01 .. 2024-05 months were never requested (the first backfill used
  `--months 15`, newest first). Not yet known: whether those months have enough aircraft density.

### 2026-12-09 — Steps 1–4 built (no data, no compute; uncommitted on `docs/agent-ml-plan`)

What exists now:

| Piece | Where |
|---|---|
| Policy (rules 1–7, 9 as code), `check_proposal`, corrected rule `adjusted_rule`, explanation check (rule 8) | `src/lib/agent_ml/policy.py` |
| Append-only ledger with a hash chain (an edited or deleted line is detected; markdown view generated) | `src/lib/agent_ml/ledger.py` |
| Session (`submit` → ledger row, whatever the outcome), the five LLM tools, no tool that runs or promotes | `src/lib/agent_ml/session.py` |
| Fake runner + scripted proposer; verdict still from the real `rules.evaluate` | `src/lib/agent_ml/fakes.py`, `scripts/agent_ml.py --dry-run` |
| Frozen templates copied from exp 2 and exp 4 (+ `agent:` block with prior arms) | `experiments/_templates/weather_fog.yml`, `weather_prod.yml` |
| 26 adversarial cases + a control + 4 tool/ledger checks; unit tests | `tests/test_agent_ml_adversarial.py`, `tests/test_agent_ml.py` |
| Chance-pass check (step 3b) | `src/lib/agent_ml/chance.py`, `scripts/agent_ml_chance.py` |

Tests have teeth: five deliberate weakenings of the policy (rule check off, frozen check off, repeat
check off, budgets off, vocabulary off) each made the adversarial file fail (5, 7, 2, 2 and 1 cases).
Full suite: 273 passed; the 22 errors are `tests/test_geometry.py` needing Java for Spark and fail the
same on `main` (not part of this work).

Clarifications that the code forced (the rules above stay; these make them exact):

- **Rule 1/2 — what the agent writes.** A proposal is the template with only `name`, `description`,
  the candidate arm's `add:` list and a *derived* `results_table` (`skywatch.ml.agent_ml_<name>`)
  different. The candidate arm is the one the rule judges (`C` on `weather_fog`, `S` on `weather_prod`);
  the baseline arm is frozen; no other arm is allowed; at most 6 columns; names match `agent_[a-z0-9_]+`.
- **Rule 6 — the correction lives in the spec.** For the n-th proposal, code writes the corrected bar
  into the spec's `rule:` (2.0 %, 2.5 %, 3.0 % … on both templates); the policy rejects a proposal whose
  rule is anything else. Only a *positive* mean-gain bar moves; the clear-day guard (-1 %) and win counts
  do not. n counts every proposal that passed the policy on that template (pending, approved, declined,
  run) — a policy rejection does not use budget, but a session is capped at 10 rejections (a retry loop).
- **Rule 7 — repeats.** The key is the template plus the sorted column set. Arc 1's column sets are
  pre-loaded as `prior_arms` in each template, so the agent cannot "discover" them again.
- **Rule 8 — the explanation.** Every number in the LLM's text must be (within rounding) in the verdict
  line or the results it read; otherwise the text is not stored (a ledger update records why).
- **Step 4 count.** 26 hostile cases, not 15. Each must be rejected with a named code.

#### Step 3b result — chance-pass rate of the frozen rules

Sign-flip permutation on the finished Arc 1 results (5,000 shuffles per row; the observed verdicts
reproduce: exp 2 CONFIRMED 18/20 fog +11.7 %, exp 4 NOT CONFIRMED 18/27 +2.1 %).

| Template (days) | chance of a pass per proposal, n = 1 … 8 | P(≥ 1 false pass) in the first 3 | in the first 8 |
|---|---|---|---|
| `weather_fog` (40) | 0.96 %, 1.5 %, 1.4 %, 1.2 %, 1.5 %, 0.8 %, 1.1 %, 1.0 % | 3.8 % | 9.0 % |
| `weather_prod` (27) | 0.64 %, 0.10 %, 0.06 %, 0 … | 0.8 % | 0.8 % |

Reading it honestly:

- The budget of 3 per session and 8 per template meets the plan's bar (≤ 10 %), but only just on
  `weather_fog` (9.0 %). Kept as it is.
- **The win-count clauses, not the correction, keep the chance low.** The correction adds little here
  (p is already about 1 %). It does cost something: on `weather_prod` the second proposal needs +2.5 %,
  and the one real result we have there was +2.1 %. The correction is a trade (fewer false passes later,
  hides small real gains). Open for the user: keep `gain_bar_step` at 0.5 points, lower it, or set 0.
- **This number is a floor, not the real false-pass rate.** A sign flip assumes each day is an
  independent coin. A column that proxies for something shared by all days (the era effect that exp 3 had
  to rule out) shifts all days the same way, and the test cannot see that. The real protection against
  that is the human reading the proposal and the ledger, not this table.

### 2026-12-09 — Rule 6 decision (user): lower the correction if it helps, else set it to 0 → set to 0

The user's instruction: "lower it if it helps, then set it to 0". Step 3b re-run with 8,000 shuffles per row
(P(≥ 1 false pass) in the first 8 proposals; sampling noise about ±0.4 points):

| Template | step 0.5 points | step 0.25 points | step 0 |
|---|---|---|---|
| `weather_fog` | 9.7 % | 10.3 % | 10.4 % |
| `weather_prod` | 0.9 % | 1.3 % | 5.1 % |

Reading: on `weather_fog` the three settings differ by less than the noise, so the correction did not
help there; on `weather_prod` it helps in the numbers but that template is already far under 10 %, and the
correction hides small real gains (the one real result there was +2.1 % against a +2.5 % bar for the second
proposal). Decision: **`gain_bar_step: 0` in both templates** (the mechanism stays in code and is tested
with a 0.5-point step). To keep the 10 % target without it, `weather_fog` is capped at **7 proposals**
(`max_proposals: 7`, about 9 %); `weather_prod` stays at 8 (5.1 %). Session cap stays 3.
Rule 6, as shipped: budgets (3 per session, 7 or 8 per template), no per-proposal correction.

Also built: `folds.kind: holdout` and per-arm `train_days` in the experiment loader and runner, for the
learning-curve experiment in `docs/DATA_SCALEUP_PLAN.md` step 5 (the loader refuses a pool that contains
a held-out day; the agent's candidate arm cannot set `train_days`, an adversarial case pins that).
