"""M3 Gate B driver (docs/M3_WARNING_PLAN.md section 5). NOT RUN YET: every command changes the workspace and needs the user's go-ahead.

    python scripts/m3_gate_b.py setup overload        # create the test table and view (REPLAY data, never the real demand_forecast)
    python scripts/m3_gate_b.py create-alert          # the alert on the test view, email to the workspace user (looked up, never stored)
    python scripts/m3_gate_b.py switch quiet|overload # replace the test rows
    python scripts/m3_gate_b.py status                # the alert as the workspace reports it
    python scripts/m3_gate_b.py cleanup               # trash the alert, drop the test view and table

Auth: DATABRICKS_HOST and DATABRICKS_TOKEN from the environment (a placeholder token works where a proxy injects the real one).
Warehouse: GATE_B_WAREHOUSE_ID. Schema: GATE_B_SCHEMA (default skywatch.stream).
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from lib import gate_b as gb  # noqa: E402

SCHEMA = os.environ.get("GATE_B_SCHEMA", "skywatch.stream")


def call(method: str, path: str, body: dict | None = None) -> dict:
    host = os.environ["DATABRICKS_HOST"].rstrip("/")
    req = urllib.request.Request(host + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {os.environ.get('DATABRICKS_TOKEN', '')}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:   # say what the workspace said, not just the status code
        raise SystemExit(f"{method} {path} failed: HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:600]}") from None


def sql(statement: str) -> dict:
    wh = os.environ["GATE_B_WAREHOUSE_ID"]
    out = call("POST", "/api/2.0/sql/statements", {"warehouse_id": wh, "wait_timeout": "50s", "statement": statement})
    state = out.get("status", {}).get("state")
    if state != "SUCCEEDED":
        raise SystemExit(f"statement failed ({state}): {out.get('status', {}).get('error', {}).get('message', '')[:300]}")
    return out


def workspace_user_email() -> str:
    return call("GET", "/api/2.0/preview/scim/v2/Me")["userName"]


def plan(cmd: str, arg: str | None) -> list[str]:
    """The SQL each command would run, as text (pure, tested). The alert itself is created through the API, not SQL."""
    if cmd == "setup":
        return [gb.bins_table_sql(SCHEMA, arg or "overload"), gb.view_sql(SCHEMA)]
    if cmd == "switch":
        if arg not in ("overload", "quiet"):
            raise SystemExit("switch needs 'overload' or 'quiet'")
        return [gb.bins_table_sql(SCHEMA, arg)]
    if cmd == "cleanup":
        return gb.cleanup_sql(SCHEMA)
    return []


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("setup", "create-alert", "switch", "status", "cleanup"):
        print(__doc__)
        return 2
    cmd, arg = argv[0], (argv[1] if len(argv) > 1 else None)
    for stmt in plan(cmd, arg):
        sql(stmt)
        print("ok:", stmt[:90])
    if cmd == "create-alert":
        body = gb.alert_request(os.environ["GATE_B_WAREHOUSE_ID"], workspace_user_email(), gb.alert_query(SCHEMA))
        out = call("POST", "/api/2.0/alerts", body)
        print("created alert", out.get("id"))
    elif cmd in ("status", "cleanup"):
        found = [a for a in call("GET", "/api/2.0/alerts").get("alerts", []) if a.get("display_name") == gb.DISPLAY_NAME]
        for a in found:
            if cmd == "status":
                ev = call("GET", f"/api/2.0/alerts/{a['id']}").get("evaluation", {})   # the state lives under `evaluation`, not on the list item
                print(time.strftime("%H:%M:%S"), a.get("id"), a.get("lifecycle_state"), ev.get("state"), ev.get("last_evaluated_at", ""))
            else:
                call("DELETE", f"/api/2.0/alerts/{a['id']}")
                print("trashed alert", a["id"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
