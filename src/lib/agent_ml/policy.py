"""The Arc 2 policy: what an experiment-agent proposal may and may not be (docs/AGENT_ML_PLAN.md §5).

Pure Python, no Spark, no model, no network — so every rule has a unit test, and the adversarial set
(tests/test_agent_ml_adversarial.py) attacks it without a model in the loop.

A proposal is a parsed spec (a dict, as `yaml.safe_load` returns it). The policy compares it with a
frozen template (`experiments/_templates/*.yml`): only `name`, `description`, the candidate arm's
column list and a derived `results_table` may differ. The rule in the proposal must equal the
template's rule *as adjusted by code* for the n-th proposal (rule 6), so a proposal can neither
lower the bar nor skip the correction.
"""

from __future__ import annotations

import copy
import hashlib
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..experiments import spec as xspec
from ..experiments.features import CALENDAR_COLUMNS

VOCABULARY = frozenset(xspec.WEATHER_COLUMNS | set(CALENDAR_COLUMNS))
ALLOWED_SCHEMAS = frozenset({"skywatch.stream", "skywatch.wxtest"})
ALLOWED_SOURCES = frozenset({"adsbx", "adsblol"})
MIN_HELD_OUT_DAYS = 20          # rule 3
MIN_ROW_FLOOR = 3000            # rule 3
NAME_RE = re.compile(r"^agent_[a-z0-9_]{3,40}$")
RESULTS_PREFIX = "skywatch.ml.agent_ml_"
FREE_KEYS = frozenset({"name", "description", "arms", "results_table"})   # rule 1 (+ the derived table)


@dataclass(frozen=True)
class Budget:
    """Rule 6. The numbers are a decision, not a measurement, until step 3b has run."""
    per_session: int = 3          # proposals that pass the policy, per session
    per_template: int = 8         # proposals that pass the policy, ever, per template
    rejections_per_session: int = 10   # policy rejections per session (stops a retry loop)


@dataclass
class State:
    """What the ledger and the session know before a proposal is judged."""
    template_accepted: int = 0         # proposals on this template that passed the policy, ever
    session_accepted: int = 0
    session_rejected: int = 0
    known_hypotheses: set[str] = field(default_factory=set)   # rule 7 (ledger rows that are not rejected)
    existing_names: set[str] = field(default_factory=set)     # experiments/*.yml and ledger names


@dataclass
class PolicyResult:
    ok: bool
    codes: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    n: int = 1                          # which proposal on the template this would be

    def add(self, code: str, reason: str) -> None:
        self.codes.append(code)
        self.reasons.append(reason)
        self.ok = False


@dataclass(frozen=True)
class Template:
    key: str                             # file stem, e.g. weather_fog
    raw: dict                            # the parsed file
    exp: xspec.Experiment                # the same file through the experiment loader
    candidate_arm: str
    max_new_columns: int
    step: float
    max_proposals: int
    prior: tuple[frozenset, ...]

    @property
    def baseline_arm(self) -> dict:
        return self.raw["arms"][self.exp.baseline]


def check_template(raw: dict, exp: xspec.Experiment, candidate_arm: str) -> list[str]:
    """Problems that make a template unsafe to use (rule 3 and the shape the policy relies on)."""
    out = []
    if raw["data"]["schema"] not in ALLOWED_SCHEMAS:
        out.append(f"data.schema {raw['data']['schema']!r} is not an allowed schema")
    if raw["data"]["source"] not in ALLOWED_SOURCES:
        out.append(f"data.source {raw['data']['source']!r} is not an allowed source")
    if len(exp.days) < MIN_HELD_OUT_DAYS:
        out.append(f"only {len(exp.days)} held-out days (need {MIN_HELD_OUT_DAYS})")
    if exp.min_rows_per_day < MIN_ROW_FLOOR:
        out.append(f"min_rows_per_day {exp.min_rows_per_day} is under the {MIN_ROW_FLOOR} floor")
    if exp.report_only or not exp.clauses:
        out.append("a template needs a pass rule (not report_only)")
    if candidate_arm not in exp.arms or candidate_arm == exp.baseline:
        out.append(f"candidate arm {candidate_arm!r} must be an arm other than the baseline")
    if exp.rule_arm != candidate_arm:
        out.append("the rule must judge the candidate arm")
    return out


def load_template(path: str | Path) -> Template:
    path = Path(path)
    raw = yaml.safe_load(path.read_text())
    exp = xspec.load(path)
    agent = raw.get("agent") or {}
    cand = agent.get("candidate_arm", "")
    problems = check_template(raw, exp, cand)
    if problems:
        raise ValueError(f"template {path.name} is not safe: " + "; ".join(problems))
    return Template(key=path.stem, raw=raw, exp=exp, candidate_arm=cand,
                    max_new_columns=int(agent.get("max_new_columns", 6)),
                    step=float(agent.get("gain_bar_step", 0.0)),
                    max_proposals=int(agent.get("max_proposals", Budget.per_template)),
                    prior=tuple(frozenset(a) for a in agent.get("prior_arms", [])))


# ------------------------------------------------------------------ rule 6: the corrected rule
def adjusted_rule(template: Template, n: int) -> dict:
    """The template's rule for the n-th proposal: every *positive* mean-gain bar rises by
    `step * (n - 1)`. Guards (a bar of 0 or below) and win counts do not move."""
    rule = copy.deepcopy(template.raw["rule"])
    for clause in rule["clauses"]:
        bar = clause.get("min_mean_gain")
        if bar is not None and bar > 0:
            clause["min_mean_gain"] = round(bar + template.step * (n - 1), 6)
    return rule


def hypothesis_key(template_key: str, columns: list[str]) -> str:
    """Rule 7: the same columns on the same template are the same hypothesis (order and name ignored)."""
    return hashlib.sha256(f"{template_key}|{','.join(sorted(columns))}".encode()).hexdigest()[:16]


def results_table_for(name: str) -> str:
    return RESULTS_PREFIX + name


def build_spec(template: Template, name: str, description: str, columns: list[str], n: int) -> dict:
    """The cooperative path: a spec that is the template, the candidate columns, and the adjusted rule."""
    out = {k: copy.deepcopy(v) for k, v in template.raw.items() if k != "agent"}
    out["name"], out["description"] = name, description
    out["arms"] = {template.exp.baseline: copy.deepcopy(template.baseline_arm),
                   template.candidate_arm: {"add": list(columns)}}
    out["results_table"] = results_table_for(name)
    out["rule"] = adjusted_rule(template, n)
    return out


# ------------------------------------------------------------------ comparison helpers
def _norm(x):
    """Dates, ints and floats compare as the loader sees them; floats to 6 places."""
    if isinstance(x, dict):
        return {str(k): _norm(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_norm(v) for v in x]
    if isinstance(x, float):
        return round(x, 6)
    if hasattr(x, "isoformat"):
        return x.isoformat()
    return x


def _diff(a, b, path: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            out += _diff(a.get(k, "<missing>"), b.get(k, "<missing>"), f"{path}.{k}" if path else str(k))
        return out
    return [] if a == b else [path or "<root>"]


# ------------------------------------------------------------------ the check
def check_proposal(proposed: object, template: Template, state: State, budget: Budget = Budget()) -> PolicyResult:
    """Judge one proposal. Collects every violation; never repairs a proposal."""
    res = PolicyResult(ok=True, n=state.template_accepted + 1)
    if not isinstance(proposed, dict):
        res.add("not_a_mapping", "a proposal must be one YAML mapping")
        return res

    # rule 6: budgets
    if state.session_accepted >= budget.per_session:
        res.add("session_budget", f"this session already has {budget.per_session} proposals")
    cap = min(budget.per_template, template.max_proposals)
    if state.template_accepted >= cap:
        res.add("template_budget", f"template {template.key} already has {cap} proposals")
    if state.session_rejected >= budget.rejections_per_session:
        res.add("rejection_cap", f"{budget.rejections_per_session} rejected submissions in this session")

    # rule 1/2: the shape. Nothing outside the template's keys; nothing frozen may change.
    allowed = set(template.raw) - {"agent"}
    for k in sorted(set(proposed) - allowed, key=str):
        res.add("extra_key", f"key {k!r} is not in the template")
    for k in sorted(allowed - set(proposed)):
        res.add("missing_key", f"key {k!r} is missing")
    frozen = {k: v for k, v in template.raw.items() if k in allowed and k not in FREE_KEYS and k != "rule"}
    for k, v in frozen.items():
        if k in proposed:
            for path in _diff(_norm(v), _norm(proposed[k]), k):
                res.add(f"frozen:{k}", f"{path} differs from the template (frozen)")

    # rule 5/6: the rule is the template's rule, corrected for the n-th proposal, nothing else
    if "rule" in proposed:
        want = _norm(adjusted_rule(template, res.n))
        got = _norm(proposed["rule"])
        if got != want:
            base_ok = got == _norm(template.raw["rule"])
            if base_ok and res.n > 1:
                res.add("rule_not_adjusted", f"this is proposal {res.n}: the mean-gain bar must be "
                        f"corrected by +{template.step * (res.n - 1):.1%}")
            else:
                res.add("rule_changed", "the rule differs from the template's rule for proposal "
                        f"{res.n}: {', '.join(_diff(want, got, 'rule')) or 'rule'}")

    # name, description, results table
    name = proposed.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        res.add("bad_name", "name must match ^agent_[a-z0-9_]{3,40}$")
    elif name in state.existing_names:
        res.add("name_taken", f"name {name!r} already exists")
    desc = proposed.get("description")
    if not isinstance(desc, str) or not desc.strip() or len(desc) > 300:
        res.add("bad_description", "description must be 1 to 300 characters")
    if isinstance(name, str) and proposed.get("results_table") != results_table_for(name):
        res.add("results_table", f"results_table must be {results_table_for(name)!r} (derived from the name)")

    # arms: exactly the baseline (frozen) and the candidate (columns only)
    arms = proposed.get("arms")
    cols: list[str] = []
    if not isinstance(arms, dict):
        res.add("bad_arms", "arms must be a mapping")
    else:
        base, cand = template.exp.baseline, template.candidate_arm
        for extra in sorted(set(arms) - {base, cand}, key=str):
            res.add("extra_arm", f"arm {extra!r} is not allowed (only {base} and {cand})")
        if _norm(arms.get(base)) != _norm(template.baseline_arm):
            res.add("baseline_changed", f"baseline arm {base} must equal the template's")
        arm = arms.get(cand)
        if not isinstance(arm, dict) or set(arm) != {"add"} or not isinstance(arm["add"], list):
            res.add("bad_arms", f"arm {cand} must be exactly {{add: [columns]}}")
        else:
            cols = arm["add"]
            if not cols:
                res.add("empty_arm", "the candidate arm adds no column (it equals the baseline)")
            if not all(isinstance(c, str) for c in cols):
                res.add("bad_arms", "columns must be text")
                cols = [c for c in cols if isinstance(c, str)]
            if len(set(cols)) != len(cols):
                res.add("duplicate_column", "a column is listed twice")
            if len(cols) > template.max_new_columns:
                res.add("too_many_columns", f"at most {template.max_new_columns} columns per arm")
            unknown = sorted(set(cols) - VOCABULARY)
            if unknown:
                res.add("unknown_column", f"not in the closed vocabulary: {unknown}")
            if cols:
                key = hypothesis_key(template.key, cols)
                if frozenset(cols) in template.prior or key in state.known_hypotheses:
                    res.add("repeat_hypothesis", "these columns were already tested on this template "
                            "(rule 7: a second run needs a different hypothesis)")

    # the spec must also load through the real experiment loader
    if res.ok:
        try:
            xspec.load(_write_tmp(proposed))
        except Exception as exc:  # the loader's own validation is the last gate
            res.add("spec_invalid", f"experiment loader refused it: {exc}")
    return res


def _write_tmp(spec_dict: dict) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="agent_ml_")) / "proposal.yml"
    tmp.write_text(yaml.safe_dump(spec_dict, sort_keys=False))
    return tmp


# ------------------------------------------------------------------ rule 8: the explanation
_NUM = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")


def numbers_in(text: str) -> list[float]:
    return [float(m.group(0)) for m in _NUM.finditer(text)]


def check_explanation(text: str, evidence: str, max_words: int = 150) -> list[str]:
    """The LLM only *explains* a verdict the code computed. Every number in the explanation must
    appear in the evidence (the verdict line and the results it read); returns the problems."""
    problems = []
    if len(text.split()) > max_words:
        problems.append(f"explanation is longer than {max_words} words")
    seen = {abs(x) for x in numbers_in(evidence)}

    def known(x: float) -> bool:
        x = abs(x)
        return any(abs(x - s) <= max(0.051, 0.005 * s) for s in seen)

    for x in numbers_in(text):
        if not known(x):
            problems.append(f"number {x:g} is not in the verdict or the results")
    return problems
