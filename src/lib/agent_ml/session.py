"""One agent session: submit proposals through the policy, record everything in the ledger.

The session is the only door between an LLM and the experiment folder. It has no method that runs a
job, edits a result, or touches a model alias (rule 10). The tools an LLM may call are the five in
`TOOL_NAMES`; `tests/test_agent_ml_adversarial.py` pins that list.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

from . import policy
from .ledger import Ledger

TOOL_NAMES = ("list_experiments", "read_results", "list_columns", "list_data_sources", "submit_spec")


def render_spec_yaml(spec: dict, template: policy.Template, n: int, pid: str) -> str:
    header = (f"# Written by the experiment agent ({pid}) from template {template.key}; proposal {n} on it.\n"
              "# The rule is the template's rule, corrected by code for this proposal number (AGENT_ML_PLAN rule 6).\n"
              "# Approve by committing this file BEFORE the run; the run's result rows carry its hash.\n")
    return header + yaml.safe_dump(spec, sort_keys=False)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


@dataclass
class Session:
    templates: dict[str, policy.Template]
    ledger: Ledger
    existing_names: set[str] = field(default_factory=set)      # experiments/*.yml
    budget: policy.Budget = field(default_factory=policy.Budget)
    accepted: int = 0
    rejected: int = 0

    def state_for(self, template_key: str) -> policy.State:
        return policy.State(
            template_accepted=self.ledger.template_accepted(template_key),
            session_accepted=self.accepted, session_rejected=self.rejected,
            known_hypotheses=self.ledger.known_hypotheses(),
            existing_names=self.existing_names | self.ledger.names())

    def submit(self, template_key: str, proposed: object, reason: str = "") -> dict:
        """Judge a proposal and write one ledger row, whatever the outcome (rule 9)."""
        pid = self.ledger.new_id()
        tpl = self.templates.get(template_key)
        name = proposed.get("name") if isinstance(proposed, dict) else None
        cols = None
        if isinstance(proposed, dict) and isinstance(proposed.get("arms"), dict) and tpl:
            arm = proposed["arms"].get(tpl.candidate_arm)
            cols = arm.get("add") if isinstance(arm, dict) and isinstance(arm.get("add"), list) else None
        if tpl is None:
            res = policy.PolicyResult(ok=False, codes=["unknown_template"], reasons=[f"no template {template_key!r}"])
        else:
            res = policy.check_proposal(proposed, tpl, self.state_for(template_key), self.budget)
        base = {"id": pid, "template": template_key, "name": name if isinstance(name, str) else None,
                "columns": cols if isinstance(cols, list) else None, "reason": reason}
        if not res.ok:
            self.rejected += 1
            self.ledger.append("proposal", status="rejected", codes=res.codes, reasons=res.reasons, **base)
            return {"id": pid, "ok": False, "codes": res.codes, "reasons": res.reasons}
        text = render_spec_yaml(proposed, tpl, res.n, pid)
        spec_hash = text_hash(text)
        self.accepted += 1
        self.ledger.append("proposal", status="pending", n=res.n, spec_hash=spec_hash,
                           hypothesis=policy.hypothesis_key(template_key, cols), **base)
        return {"id": pid, "ok": True, "n": res.n, "spec_hash": spec_hash, "spec_text": text}

    # -- the human's door (the commit is the approval; the script calls this after the commit exists)
    def approve(self, pid: str, by: str) -> None:
        self._require(pid, "pending")
        self.ledger.append("update", id=pid, status="approved", approved_by=by)

    def decline(self, pid: str, by: str) -> None:
        self._require(pid, "pending")
        self.ledger.append("update", id=pid, status="declined", approved_by=by)

    def record_result(self, pid: str, passed: bool | None, verdict: str) -> None:
        """The verdict line is whatever `rules.evaluate` printed; this method never builds one."""
        self._require(pid, "approved")
        status = "failed" if passed is None else "confirmed" if passed else "not_confirmed"
        self.ledger.append("update", id=pid, status=status, verdict=verdict)

    def record_explanation(self, pid: str, text: str, evidence: str) -> list[str]:
        """Rule 8: store the LLM's words only if every number in them is in the evidence."""
        problems = policy.check_explanation(text, evidence)
        if problems:
            self.ledger.append("update", id=pid, explanation_rejected=problems)
        else:
            self.ledger.append("update", id=pid, explanation=text)
        return problems

    def _require(self, pid: str, status: str) -> None:
        got = self.ledger.proposals().get(pid, {}).get("status")
        if got != status:
            raise ValueError(f"{pid} is {got!r}, not {status!r}")


class Toolbox:
    """What the LLM may call. Read-only, except `submit_spec`, which only writes a ledger row."""

    def __init__(self, session: Session, results_reader: Callable[[str], dict] | None = None,
                 experiments_dir: Path | None = None):
        self.s, self.read, self.dir = session, results_reader or (lambda name: {}), experiments_dir

    def call(self, name: str, args: dict | None = None):
        if name not in TOOL_NAMES:
            raise KeyError(f"unknown tool {name!r}")
        return getattr(self, name)(**(args or {}))

    def list_experiments(self) -> list[dict]:
        rows = [{"name": p["name"], "template": p["template"], "status": p["status"],
                 "verdict": p.get("verdict")} for p in self.s.ledger.proposals().values()]
        return rows + [{"name": n, "template": None, "status": "human-run"} for n in sorted(self.s.existing_names)]

    def read_results(self, name: str) -> dict:
        return self.read(name)

    def list_columns(self) -> dict:
        return {"vocabulary": sorted(policy.VOCABULARY),
                "weather": sorted(policy.xspec.WEATHER_COLUMNS), "calendar": sorted(policy.CALENDAR_COLUMNS)}

    def list_data_sources(self) -> list[dict]:
        return [{"template": k, "schema": t.exp.schema, "source": t.exp.source,
                 "held_out_days": len(t.exp.days), "candidate_arm": t.candidate_arm,
                 "tried_column_sets": [sorted(p) for p in t.prior]} for k, t in self.s.templates.items()]

    def submit_spec(self, template: str, spec: dict, reason: str = "") -> dict:
        out = self.s.submit(template, spec, reason)
        return {k: v for k, v in out.items() if k != "spec_text"}   # the model never needs the file text


def existing_experiment_names(experiments_dir: Path) -> set[str]:
    return {yaml.safe_load(p.read_text())["name"] for p in Path(experiments_dir).glob("*.yml")}

