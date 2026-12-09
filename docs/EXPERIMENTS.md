# Experiments: pre-registered, checkpointed, reproducible

Arc 1 (weather, `docs/WEATHER_PLAN.md`) ran four experiments and taught five things. This is how
they became a small framework, and the interface the later experiment agent (AGENT-ML) uses.

| Lesson from Arc 1 | Where it lives now |
|---|---|
| Write the pass rule before the run | the `rule:` block of `experiments/<name>.yml`, committed first; every result row carries the spec's hash |
| A stopped run must lose almost nothing | `src/run_experiment.py` saves each (fold, arm, seed) fit as it ends; `lib/experiments/checkpoint.py` skips finished fits and refuses to mix two data builds |
| Never mix data sources inside one experiment | `data.source` in the spec, stored in `ml.experiment_runs` |
| Compare on many days, not one | `folds:` (`days` or matched `pairs`), leave-days-out; `lib/experiments/folds.py` |
| Controls matter (era, season) | arms may add calendar columns (`era_day`, `doy_sin`, `doy_cos`) next to weather columns |

## Pieces

```
experiments/*.yml           the specs (weather_exp2_fog, weather_exp3_ablation, weather_exp4_prod_sky)
src/lib/experiments/        spec, folds, rules, checkpoint, features   (plain Python, unit-tested)
src/run_experiment.py       the one notebook that runs any spec
resources/skywatch.experiment.job.yml   databricks bundle run skywatch_experiment -t dev --var="experiment=<name>"
skywatch.ml.<results_table> one row per (day, arm, seed): mae, n, spec_hash, data_rows
skywatch.ml.experiment_runs one row per finished experiment: spec hash, source, rows, verdict
```

## How to run a new experiment

1. Copy a spec, change `name`, `arms`, `days`/`folds`, `rule`, `results_table`. Commit it **before** running.
2. `databricks bundle deploy -t dev --var="experiment=<name>"`, then `bundle run skywatch_experiment -t dev --var="experiment=<name>"`.
3. Read the verdict line and the `experiment_runs` row. A quota stop is safe: run again and it continues.

## Proof that the move changed nothing

The runner re-ran experiment 4 (54 of 54 day scores identical to the original, 18/27, +2.1 %,
NOT CONFIRMED) and experiment 2 (80 of 80 identical, 18/20 fog days, +11.7 % / +13.4 %, CONFIRMED).
Experiment 3 (report only) was not re-run; its spec is kept as it was run.

## What is deliberately not here

The first experiment (`src/train_eta_weather.py`, Hyperopt per arm, one test day) stays as it was:
it is the contrast that motivated the rest. Hyper-parameters in specs always come from a named
model (`params_from`), so arms differ in features only.

## For the experiment agent (Arc 2)

The agent's job reduces to: write a spec file, show it to a human, run `skywatch_experiment`, read
`experiment_runs`. The rule is data, the run is checkpointed, and the audit row already exists.
