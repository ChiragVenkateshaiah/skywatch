# SkyWatch: FDE roadmap (Genie, warnings, and one article per milestone)

Written 2026-12-16. It adds to `docs/CAPABILITIES_ROADMAP.md`; it does not replace it.

## 1. Goal

The advice from Databricks FDEs at a Builders event: build something that predicts, and that also
notifies you before something happens.

Target story: **a model predicts, Genie explains, an alert warns, and benchmarks prove it.**

Built on Databricks Free Edition. This is a demo of a business case, not a commercial product
(Free Edition does not allow commercial use).

## 2. Business use case

An arrivals supervisor at KATL asks: *"Is the next hour going to be heavy, and do I need more
ground crew?"*

SkyWatch can show the predicted arrival load, how sure it is, and unusual flights. It has **no
gate or crew data**, so it cannot say how many crews are needed. The person decides.

**Design rule:** the ML models predict. Genie only queries and explains those predictions.

## 3. Brainstorm: Genie ideas

"Genie space" (some newer docs say "Genie Agents") is the question-and-answer surface for a
business user. **Genie Code CLI** (`genie` in the terminal) is a coding agent for the builder.

| ID | Build | Why an FDE cares | Size |
|---|---|---|---|
| G1 | **Arrivals desk space:** upgrade the existing "SkyWatch — KATL Arrival Manager" space with predictions, ranges, demand forecast and flags | A real user and a real question | M |
| G2 | **Trusted answers:** tested SQL functions, such as arrivals in the next N minutes and capacity risk | Important numbers come from checked logic | S–M |
| G3 | **Benchmarks:** questions with correct answers, scored by Genie | "How do you know it is right?" has a number | S–M |
| G4 | **Alert, then ask:** an alert reports a coming overload; the user asks Genie why | Predict, warn, explain | M (needs B2) |
| G5 | **Scorecard questions:** "How often was the range right last week?" | The system reports its own doubt | S (needs scored data) |
| G6 | **Space as code:** the space definition lives in the repo and is deployed from the terminal | Repeatable for a customer | M |

**Suggestion (accepted as the working order):** G2 → G1 → G3, then B2 and G4.

## 4. Milestones

Each milestone ends with a working result, then one article. Sizes: S up to 1 day, M 2–4 days,
L 1 week or more. Quota means Free Edition compute.

### M0: the weekend post (range and the FDE advice)

- Draft: `docs/SKYWATCH_PREDICT_AND_WARN_ARTICLE.md`.
- Add the event name and repo link; restart the App, take the screenshot, stop it.
- Merge PRs #73 → #74 → #75, then open the PR for `feat/m1-range-ship`.
- **Done when:** the post is published.

### M1: check the ground (quota: low, size: S)

- D2: can usage be read from `system.billing.usage`?
- Read the existing Genie space (read-only) and note what is missing.
- B2 test only: can an SQL Alert send an email on Free Edition?
- **Done when:** each of the three has a yes or no with evidence. If email fails, choose another
  notification route before M3.
- **Article:** none. The findings go into the M2 article.

### M2: the arrivals desk (quota: low to medium, size: M–L)

- G2 → G1 → G3. G6 if it stays small.
- Write the benchmark questions, their correct answers and the pass bar **before** the first run.
- **Done when:** the benchmark run meets the agreed bar, or the miss is written down.
- **Article (working title):** "My model predicts. Genie explains. Benchmarks keep it honest."

### M3: it warns me (quota: low to test, high if scheduled; size: M–L)

- B2 (alert on forecast above capacity), B3 (monitor fixes), B1 (coverage check), C3 (demand
  season and trend), G4, and G5 if there is scored data.
- Write the alert rule and how to judge false alarms **before** turning it on.
- **Done when:** a notification arrives from a replayed overload, and false alarms are counted.
- **Article (working title):** "The second half of the advice: now it warns me."

### M4: the experiment agent (quota: high, size: M)

- C1 (live proposals only), then C2 (one real run with human approval, then the write-up).
- Plan: `docs/AGENT_ML_PLAN.md`.
- **Done when:** one ledger entry matches the `experiment_runs` row.
- **Article (working title):** "I let an agent run my experiments, inside rules it cannot change."

### Later, or waiting

B4 (chat tools return the range; **parked 2026-12-30**: the range items pass, but the golden bar was missed by one point because of the flaky `doc-05` / `doc-06` pair; retry after that reliability is fixed as its own versioned prompt change, see `docs/M1_RANGE_SHIP_PLAN.md`), B5 (briefing wording and test),
B6 (usable-day rule in the gold build), C4 (Chronos fine-tune), C5 (live weather), C6 (labels,
then a learned irregularity model), C7 (Transformer retry), D1 (ops-agent test set), D3 (better
Genie answers in chat), D4 (roadmap "Where we stopped"), D5 (drop `skywatch.wxtest`, declined
for now).

## 5. Rules for every article

- Frame it as building on Databricks, and show what is new since the last one.
- The author types `@Databricks` in LinkedIn. The Databricks logo goes on the thumbnail
  (`docs/media/brand/`). Never imply Databricks endorses the project.
- Say what failed or is missing. Label replayed data as a replay.
- Claim a feature only after it ran on this workspace.
- No person is named without permission.

## 6. Open points (not verified)

- Whether Genie Code CLI works on Free Edition. Installing it runs a downloaded script, so it
  needs explicit approval.
- Whether SQL Alert email works on Free Edition (M1 test).
- The size of the free monthly Genie allowance. After it, Genie is pay-as-you-go.
- Whether the Beta benchmark commands (`databricks genie genie-create-eval-run`) work here.

## 7. Sources

- [Genie Code CLI, general availability](https://www.databricks.com/blog/genie-code-cli-generally-available-local-coding-agent-data-and-ai)
- [Free Edition limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations)
- [Notification destinations](https://docs.databricks.com/aws/en/admin/workspace-settings/notification-destinations.md)
