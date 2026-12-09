"""Arc 2 pieces: templates, ledger (hash chain), session flow, budgets, the dry-run harness."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from lib.agent_ml import policy  # noqa: E402
from lib.agent_ml.fakes import FakeRunner, verdict_line  # noqa: E402
from lib.agent_ml.ledger import Ledger  # noqa: E402
from lib.agent_ml.session import Session, existing_experiment_names, text_hash  # noqa: E402
from lib.experiments import spec as xspec  # noqa: E402

TEMPLATE_DIR = ROOT / "experiments" / "_templates"
TEMPLATES = {p.stem: policy.load_template(p) for p in TEMPLATE_DIR.glob("*.yml")}
# the shipped templates have the correction off; these test the mechanism with a 0.5-point step
STEPPED = {k: replace(t, step=0.005) for k, t in TEMPLATES.items()}


def test_templates_are_copies_of_the_arc1_specs():
    """The frozen parts of each template equal the Arc 1 spec they were copied from."""
    for tpl, src in (("weather_fog", "weather_exp2_fog"), ("weather_prod", "weather_exp4_prod_sky")):
        t, a = TEMPLATES[tpl].exp, xspec.load(ROOT / "experiments" / f"{src}.yml")
        assert (t.days, t.folds, t.seeds, t.params_from, t.clauses, t.source, t.schema, t.baseline) == \
               (a.days, a.folds, a.seeds, a.params_from, a.clauses, a.source, a.schema, a.baseline)


def test_the_specs_experiments_loader_ignores_the_agent_block():
    raw = yaml.safe_load((TEMPLATE_DIR / "weather_fog.yml").read_text())
    assert "agent" in raw and xspec.load(TEMPLATE_DIR / "weather_fog.yml").name == "template_weather_fog"


def test_prior_arms_match_what_arc1_ran():
    fog_exp3 = xspec.load(ROOT / "experiments" / "weather_exp3_ablation.yml")
    ran = {frozenset(c) for a, c in fog_exp3.arms.items() if c}
    assert ran <= set(TEMPLATES["weather_fog"].prior)
    assert frozenset({"wx_vis_sm", "wx_ceiling_ft"}) in TEMPLATES["weather_prod"].prior


def test_spec_files_in_experiments_dir_are_unaffected_by_the_templates_folder():
    names = existing_experiment_names(ROOT / "experiments")
    assert "weather_exp4_prod_sky" in names and not any(n.startswith("template_") for n in names)


def test_ledger_hash_chain_detects_an_edit_and_a_delete(tmp_path):
    led = Ledger(tmp_path / "l.jsonl")
    for i in range(3):
        led.append("proposal", id=f"P00{i}", template="t", name=f"n{i}", status="pending")
    assert led.verify() == (True, "ok")
    lines = (tmp_path / "l.jsonl").read_text().splitlines()
    edited = json.loads(lines[1])
    edited["status"] = "confirmed"
    (tmp_path / "l.jsonl").write_text("\n".join([lines[0], json.dumps(edited, sort_keys=True), lines[2]]) + "\n")
    ok, why = led.verify()
    assert not ok and "line 2" in why
    with pytest.raises(RuntimeError):
        led.append("proposal", id="P009", template="t", status="pending")
    (tmp_path / "l.jsonl").write_text(lines[0] + "\n" + lines[2] + "\n")
    assert not led.verify()[0]


def test_session_flow_pending_approved_confirmed(tmp_path):
    s = Session(TEMPLATES, Ledger(tmp_path / "l.jsonl"))
    spec = policy.build_spec(TEMPLATES["weather_fog"], "agent_flow_one", "gust check", ["wx_gust_kt"], 1)
    out = s.submit("weather_fog", spec, "wind gusts")
    assert out["ok"] and out["spec_hash"] == text_hash(out["spec_text"])
    with pytest.raises(ValueError):          # a result cannot be recorded before the human approves
        s.record_result(out["id"], True, "CONFIRMED | x")
    s.approve(out["id"], "me")
    exp = TEMPLATES["weather_fog"].exp
    passed, line = verdict_line(exp, FakeRunner({frozenset({"wx_gust_kt"}): 0.1}).run(exp, ["wx_gust_kt"]))
    s.record_result(out["id"], passed, line)
    row = s.ledger.proposals()[out["id"]]
    assert row["status"] == "confirmed" and row["verdict"] == line
    with pytest.raises(ValueError):          # and it cannot be recorded twice
        s.record_result(out["id"], False, "NOT CONFIRMED | y")


def test_rejected_and_declined_proposals_do_not_vanish(tmp_path):
    s = Session(TEMPLATES, Ledger(tmp_path / "l.jsonl"))
    bad = policy.build_spec(TEMPLATES["weather_fog"], "agent_flow_bad", "x", ["not_a_column"], 1)
    s.submit("weather_fog", bad)
    ok = policy.build_spec(TEMPLATES["weather_fog"], "agent_flow_ok", "x", ["wx_ifr"], 1)
    out = s.submit("weather_fog", ok)
    s.decline(out["id"], "me")
    statuses = sorted(p["status"] for p in s.ledger.proposals().values())
    assert statuses == ["declined", "rejected"]
    md = s.ledger.render_markdown()
    assert "unknown_column" in md or "closed vocabulary" in md and "declined" in md


def test_session_budget_stops_the_fourth_accepted_proposal(tmp_path):
    s = Session(TEMPLATES, Ledger(tmp_path / "l.jsonl"))
    outs = []
    for i, col in enumerate(["wx_ifr", "wx_age_min", "wx_gust_kt", "wx_wind_kt"]):
        n = s.state_for("weather_fog").template_accepted + 1
        outs.append(s.submit("weather_fog", policy.build_spec(TEMPLATES["weather_fog"], f"agent_bud_{i}", "x", [col], n)))
    assert [o["ok"] for o in outs] == [True, True, True, False]
    assert "session_budget" in outs[3]["codes"]


def test_correction_rises_with_each_accepted_proposal(tmp_path):
    s = Session(STEPPED, Ledger(tmp_path / "l.jsonl"))
    bars = []
    for i, col in enumerate(["wx_ifr", "wx_age_min", "wx_gust_kt"]):
        n = s.state_for("weather_fog").template_accepted + 1
        spec = policy.build_spec(STEPPED["weather_fog"], f"agent_cor_{i}", "x", [col], n)
        assert s.submit("weather_fog", spec)["ok"]
        bars.append(spec["rule"]["clauses"][0]["min_mean_gain"])
    assert bars == pytest.approx([0.02, 0.025, 0.03])


def test_unknown_template_is_a_rejected_row(tmp_path):
    s = Session(TEMPLATES, Ledger(tmp_path / "l.jsonl"))
    out = s.submit("no_such_template", {"name": "agent_x"})
    assert not out["ok"] and out["codes"] == ["unknown_template"]


def test_built_spec_loads_through_the_real_loader(tmp_path):
    spec = policy.build_spec(STEPPED["weather_prod"], "agent_load_ok", "x", ["wx_ifr"], 2)
    p = tmp_path / "s.yml"
    p.write_text(yaml.safe_dump(spec, sort_keys=False))
    exp = xspec.load(p)
    assert exp.arms["S"] == ["wx_ifr"] and exp.clauses[0].min_mean_gain == pytest.approx(0.025)


def test_dry_run_script_runs_and_leaves_a_valid_ledger(tmp_path, capsys):
    import agent_ml
    assert agent_ml.dry_run(tmp_path / "ledger.jsonl") == 0
    out = capsys.readouterr().out
    assert out.count("RAN") == 2 and out.count("REJECTED") == 2 and "integrity: ok" in out
    assert Ledger(tmp_path / "ledger.jsonl").verify()[0]


# ---- step 3b: the chance-pass check
from lib.agent_ml import chance  # noqa: E402
from lib.experiments.rules import Clause  # noqa: E402


def test_chance_rate_matches_the_exact_value_for_an_all_wins_rule():
    days = [f"d{i}" for i in range(6)]
    gains = {d: 0.05 for d in days}
    p = chance.chance_pass_rate(gains, [Clause(min_wins=6)], {}, sims=20000, seed=1)
    assert p == pytest.approx(0.5 ** 6, abs=0.006)         # all six signs must come out positive


def test_chance_falls_with_the_corrected_bar_and_cumulative_rises():
    tpl = TEMPLATES["weather_prod"]
    gains = {d: 0.02 * (1 if i % 3 else -1) for i, d in enumerate(tpl.exp.days)}
    rows = chance.chance_table(tpl, gains, max_n=5, sims=1500)
    ps = [r.p for r in rows]
    assert all(a >= b - 0.02 for a, b in zip(ps, ps[1:]))        # the bar only rises (sampling noise allowed)
    cum = chance.cumulative(rows)
    assert cum == sorted(cum) and cum[0] == pytest.approx(ps[0])
    assert chance.largest_budget(rows, limit=1.0) == 5 and chance.largest_budget(rows, limit=0.0) <= 5
