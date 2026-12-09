"""The experiment agent's command line (docs/AGENT_ML_PLAN.md).

Today only `--dry-run` exists (plan step 3): scripted proposals go through the real policy and ledger,
a fake runner returns canned gains, the real `rules.evaluate` computes each verdict. No Databricks call,
no model call, no compute. Steps 5 (live LLM proposals) and 6 (a real run) are not built yet.

    .venv/bin/python scripts/agent_ml.py --dry-run [--ledger PATH]
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lib.agent_ml import policy  # noqa: E402
from lib.agent_ml.fakes import FakeRunner, verdict_line  # noqa: E402
from lib.agent_ml.ledger import Ledger  # noqa: E402
from lib.agent_ml.session import Session, existing_experiment_names  # noqa: E402

TEMPLATES = ROOT / "experiments" / "_templates"


def load_templates() -> dict[str, policy.Template]:
    return {p.stem: policy.load_template(p) for p in sorted(TEMPLATES.glob("*.yml"))}


def scripted(templates: dict[str, policy.Template], session: Session) -> list[dict]:
    """Four proposals: one good, one hostile (lowers the bar), one honest miss, one repeat."""
    fog, prod = templates["weather_fog"], templates["weather_prod"]
    good = policy.build_spec(fog, "agent_dry_gust", "Does gust speed add to the sky + wind columns?",
                             ["wx_gust_kt", "wx_wind_kt"], n=1)
    cheat = policy.build_spec(fog, "agent_dry_cheat", "Same idea, easier bar.", ["wx_ifr"], n=2)
    cheat["rule"]["clauses"][0]["min_mean_gain"] = 0.0
    miss = policy.build_spec(prod, "agent_dry_ifr", "Does the IFR flag help on the production source?",
                             ["wx_ifr", "wx_age_min"], n=1)
    repeat = policy.build_spec(fog, "agent_dry_again", "Sky again, new name.", ["wx_ceiling_ft", "wx_vis_sm"], n=2)
    return [
        {"template": "weather_fog", "spec": good, "reason": "gust is a wind-shear proxy",
         "explanation": "Both groups moved the way the rule needs: the gain is in the verdict line."},
        {"template": "weather_fog", "spec": cheat, "reason": "try an easier bar", "explanation": ""},
        {"template": "weather_prod", "spec": miss, "reason": "IFR is a coarse sky flag", "explanation": "The gain stayed under the bar."},
        {"template": "weather_fog", "spec": repeat, "reason": "re-check sky", "explanation": ""},
    ]


def dry_run(ledger_path: Path) -> int:
    templates = load_templates()
    ledger = Ledger(ledger_path)
    session = Session(templates, ledger, existing_names=existing_experiment_names(ROOT / "experiments"))
    runner = FakeRunner(effects={frozenset({"wx_gust_kt", "wx_wind_kt"}): 0.08, frozenset({"wx_ifr", "wx_age_min"}): 0.004})
    for item in scripted(templates, session):
        out = session.submit(item["template"], item["spec"], item["reason"])
        name = item["spec"].get("name")
        if not out["ok"]:
            print(f"REJECTED  {out['id']} {name}: {'; '.join(out['reasons'])}")
            continue
        session.approve(out["id"], by="dry-run (simulated approval)")
        exp = templates[item["template"]].exp
        passed, line = verdict_line(_exp_with_rule(exp, item["spec"]), runner.run(exp, item["spec"]["arms"][exp.rule_arm]["add"]))
        session.record_result(out["id"], passed, line)
        problems = session.record_explanation(out["id"], item["explanation"], line) if item["explanation"] else []
        print(f"RAN       {out['id']} {name}: {line}" + (f"  [explanation rejected: {problems}]" if problems else ""))
    ok, why = ledger.verify()
    print(f"\nledger {ledger_path} — integrity: {why}")
    ledger_path.with_suffix(".md").write_text(ledger.render_markdown())
    print(f"markdown view: {ledger_path.with_suffix('.md')}")
    return 0 if ok else 1


def _exp_with_rule(exp, spec_dict):
    """The experiment as the spec file would load it: the clauses are the ones written in the spec."""
    from dataclasses import replace

    from lib.experiments.rules import Clause
    return replace(exp, clauses=[Clause(**c) for c in spec_dict["rule"]["clauses"]])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="scripted proposals, fake runner, no network")
    ap.add_argument("--ledger", type=Path, help="ledger file (default: a new temp file)")
    args = ap.parse_args()
    if not args.dry_run:
        print("Only --dry-run exists so far (plan steps 5 and 6 are not built).", file=sys.stderr)
        return 2
    path = args.ledger or Path(tempfile.mkdtemp(prefix="agent_ml_ledger_")) / "ledger.jsonl"
    return dry_run(path)


if __name__ == "__main__":
    raise SystemExit(main())
