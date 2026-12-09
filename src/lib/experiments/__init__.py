"""Pre-registered, checkpointed experiments (docs/WEATHER_PLAN.md, Arc 1 lessons).

An experiment is a small spec file (`experiments/*.yml`) committed **before** the run:

- `spec`        load and validate a spec, hash its bytes;
- `folds`       leave-days-out folds;
- `rules`       the pass rule as data, evaluated on per-day gains;
- `checkpoint`  which (fold, arm, seed) fits remain, and the "data changed" guard;
- `features`    calendar columns for control arms.

Everything here is plain Python (no Spark), so it is unit-tested. `src/run_experiment.py` is the
one notebook that runs any spec."""
