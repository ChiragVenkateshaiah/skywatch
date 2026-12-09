# Experiment specs

One file per experiment, committed **before** the run. `src/run_experiment.py` reads a spec, fits
every (fold, arm, seed) that is not yet in `results_table`, saves each fit as it ends, and
evaluates the rule. Every result row carries the spec's hash, so the order "rule first, result
later" can be checked with `git log`.

Fields: `data` (schema, source tag, weather table), `folds` (`days` or matched `pairs`), `arms`
(columns added to the 18 base features), `seeds`, `params_from` (the model whose hyper-parameters
every arm uses), `results_table`, `rule` (clauses on groups of days, or `report_only`).

Run: `databricks bundle run skywatch_experiment -t dev --var=experiment=weather_exp4_prod_sky`

The three `weather_*` specs are the Arc 1 experiments as they were run (`docs/WEATHER_PLAN.md`).
