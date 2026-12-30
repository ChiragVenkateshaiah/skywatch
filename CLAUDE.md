# SkyWatch: notes for Claude sessions

SkyWatch is an arrival manager for KATL on Databricks Free Edition (see `README.md`, `docs/CAPABILITIES_ROADMAP.md`,
`docs/roadmap_fde.md`). Day-to-day next steps live in `DAILY_LOG.md` on the `daily-log` branch.

## Claude cloud setup

Use the cloud environment named **skywatch**. Its setup script builds the test venv and installs the CLI, so a fresh
session needs no manual setup. If `/opt/skywatch-venv` or `databricks` is missing, the script did not run: tell the user
and run the same steps by hand from the environment's Setup script.

- **Tests:** `PYTHONPATH=src:app /opt/skywatch-venv/bin/python -m pytest -q` (Python 3.11; `pyspark==3.5.3` does not build on 3.13).
  Lint: `/opt/skywatch-venv/bin/ruff check src app tests serving_staging`.
- **Databricks CLI:** `databricks` is **v1.20.0** on purpose. The workspace bundle state was written by v1.20.0; older
  versions (0.260, 0.299) refuse it or fail on an expired Terraform key.
- **Login:** the workspace token is a network secret on the environment; the proxy adds it to requests. Set
  `DATABRICKS_HOST` (already an environment variable) and `DATABRICKS_TOKEN=proxy-injected` (a placeholder, not a key) for CLI commands.
  Never ask for the token in chat or write it to a file.
- **Network:** only the workspace host and the usual package registries are allowed. The GitHub REST API is blocked
  for repositories not attached to the session; release downloads from github.com work.
- **Git:** commit and push before the session ends; the container is temporary. Push the working branch, not `main`.
  Do not open or merge a pull request unless asked.

## Ask before you spend

- `databricks bundle validate -t dev` is safe and free. **Ask first** before `bundle deploy`, `bundle run`, or anything
  that starts a job, warehouse or App: Free Edition has a daily compute quota, and runs can be refused with
  "Triggering new runs ... is currently disabled temporarily". Do not retry in a loop.
- The chat golden run (`scripts/eval_chat.py`) is the largest quota use. Write the pass bar down before running it.

## Project rules

- Tests and decisions are written **before** a run (see the plan files in `docs/`); record results, including misses.
- `src/lib/` is the one place to edit shared modules; run `python scripts/sync_app_lib.py` to refresh `app/lib/`
  (a test fails if they drift).
- Claim a feature only after it ran on the workspace. Label replayed data as a replay.
- The shipped chat prompt is `chat-v2.2.3`. The parked range-in-chat work (prompt `chat-v2.3.0-draft`, range columns in `src/chat_tools.sql`, 2 extra golden items) lives only on branch `parked/chat-range-part-b`; two golden sets missed the bar by one point on the flaky `doc-05` / `doc-06` pair. Do not bring it back without a fix for those items and its own gate.

## Access upkeep (for the user)

- The Databricks personal access token expires: rotate it before then and replace the network secret under the
  environment's settings, Network secrets. Revoke old tokens in the workspace (Settings, Developer, Access tokens).
- The GitHub App for Claude must stay installed on this repository for pushes.
