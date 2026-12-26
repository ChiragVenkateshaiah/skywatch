"""Build the serialized Genie space (G1) from a backup export plus sql/genie/*.txt (docs/M2_GENIE_DESK_PLAN.md, section 5).

Usage: python sql/genie/build_space.py <backup_export.json> <out_serialized_space.json>
Keeps the existing tables and their column configs; adds tables, the 7 trusted functions,
instructions and sample questions. IDs are stable (md5 of the text) so a re-run gives the same space.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEW_TABLES = ["skywatch.stream.predictions", "skywatch.stream.demand_forecast",
              "skywatch.stream.predictions_scored", "skywatch.ml.eta_interval"]


def sid(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()


def functions() -> list[str]:
    return re.findall(r"CREATE OR REPLACE FUNCTION (skywatch\.genie\.\w+)", (HERE / "functions.sql").read_text())


def build(backup: dict) -> dict:
    space = json.loads(backup["serialized_space"]) if isinstance(backup["serialized_space"], str) else backup["serialized_space"]
    have = {t["identifier"] for t in space["data_sources"]["tables"]}
    tables = space["data_sources"]["tables"] + [{"identifier": t} for t in NEW_TABLES if t not in have]
    space["data_sources"]["tables"] = sorted(tables, key=lambda t: t["identifier"])
    qs = [q.strip() for q in (HERE / "sample_questions.txt").read_text().splitlines() if q.strip()]
    space["config"] = {"sample_questions": sorted(({"id": sid(q), "question": [q]} for q in qs), key=lambda x: x["id"])}
    ins = (HERE / "instructions.txt").read_text().strip()
    space["instructions"] = {
        "text_instructions": [{"id": sid(ins), "content": [ln + "\n" for ln in ins.split("\n")]}],
        "sql_functions": sorted(({"id": sid(f), "identifier": f} for f in functions()), key=lambda x: (x["id"], x["identifier"])),
    }
    return space


if __name__ == "__main__":
    raw = Path(sys.argv[1]).read_text()
    backup = json.loads(raw[raw.index("{"):])
    Path(sys.argv[2]).write_text(json.dumps(build(backup)))
    print("tables:", len(build(backup)["data_sources"]["tables"]), "functions:", len(functions()))
