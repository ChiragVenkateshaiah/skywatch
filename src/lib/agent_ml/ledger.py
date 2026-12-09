"""The append-only proposal ledger (docs/AGENT_ML_PLAN.md rules 8 and 9).

One JSON line per event. Each line carries the hash of the line before it, so an edited or deleted
earlier line is detected by `verify()`. Nothing is ever rewritten: a status change is a new
`update` event. Rejected proposals are rows too (rule 9). The markdown view is generated from the
lines and is never the source of truth.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

GENESIS = "0" * 16
PASSED = ("pending", "approved", "declined", "running", "confirmed", "not_confirmed", "failed")


def _digest(prev: str, body: dict) -> str:
    blob = prev + json.dumps(body, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


@dataclass
class Ledger:
    path: Path

    def __post_init__(self):
        self.path = Path(self.path)

    # -- reading
    def events(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]

    def verify(self) -> tuple[bool, str]:
        prev = GENESIS
        for i, e in enumerate(self.events()):
            body = {k: v for k, v in e.items() if k not in ("hash", "prev")}
            if e.get("prev") != prev or e.get("hash") != _digest(prev, body):
                return False, f"line {i + 1} does not match its hash (the ledger was edited)"
            prev = e["hash"]
        return True, "ok"

    def proposals(self) -> dict[str, dict]:
        """Latest state per proposal id: the proposal event, then its updates folded in."""
        out: dict[str, dict] = {}
        for e in self.events():
            if e["kind"] == "proposal":
                out[e["id"]] = dict(e)
            elif e["kind"] == "update" and e["id"] in out:
                out[e["id"]].update({k: v for k, v in e.items() if k not in ("kind", "id", "prev", "hash")})
        return out

    # -- writing (append only)
    def append(self, kind: str, **fields) -> dict:
        ok, why = self.verify()
        if not ok:
            raise RuntimeError(f"refusing to append: {why}")
        events = self.events()
        prev = events[-1]["hash"] if events else GENESIS
        body = {"seq": len(events) + 1, "kind": kind, **fields}
        event = {**body, "prev": prev, "hash": _digest(prev, body)}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps(event, sort_keys=True, default=str) + "\n")
        return event

    def new_id(self) -> str:
        return f"P{len(self.proposals()) + 1:03d}"

    # -- questions the policy asks
    def template_accepted(self, template: str) -> int:
        return sum(1 for p in self.proposals().values() if p["template"] == template and p["status"] in PASSED)

    def known_hypotheses(self) -> set[str]:
        return {p["hypothesis"] for p in self.proposals().values() if p["status"] in PASSED}

    def names(self) -> set[str]:
        return {p["name"] for p in self.proposals().values() if p.get("name")}

    # -- the markdown view
    def render_markdown(self) -> str:
        ok, why = self.verify()
        props = self.proposals()
        lines = ["# Experiment-agent ledger", "",
                 f"Generated from the append-only ledger file. Integrity check: {'OK' if ok else 'FAILED — ' + why}.",
                 f"Proposals: {len(props)} | passed the policy: "
                 f"{sum(p['status'] in PASSED for p in props.values())} | rejected by the policy: "
                 f"{sum(p['status'] == 'rejected' for p in props.values())}", ""]
        for p in props.values():
            lines += [f"## {p['id']} · {p.get('name') or '(no valid name)'} · {p['template']} · **{p['status']}**", ""]
            if p.get("columns"):
                lines.append(f"- Columns: `{', '.join(p['columns'])}`")
            if p.get("n"):
                lines.append(f"- Proposal number on this template: {p['n']}")
            if p.get("reasons"):
                lines += [f"- Rejected: {r}" for r in p["reasons"]]
            if p.get("verdict"):
                lines.append(f"- Verdict (computed by code): `{p['verdict']}`")
            if p.get("spec_hash"):
                lines.append(f"- Spec hash: `{p['spec_hash']}`")
            if p.get("explanation"):
                lines.append(f"- Explanation (LLM; every number checked against the verdict): {p['explanation']}")
            lines.append("")
        return "\n".join(lines)
