"""The published model card (docs/APP_REDESIGN_PLAN.md, stage 2). Pure: no MLflow, no Spark.

The App cannot read the model registry (no EXECUTE on models on this metastore), so a small job reads the registry as a user and publishes one
row per alias to `<catalog>.ml.model_card`; the App reads that table. Every number comes from a registry tag, and a tag that is missing or
unreadable is None: the page says "not recorded", never a guess.
"""
from __future__ import annotations

import datetime as dt
import math

ALIASES = ("champion", "challenger")
COLUMNS = ["alias", "model_version", "model_name", "test_mae_min", "baseline_mae_min", "gate_verdict", "gate_holdout_date", "test_date",
           "day_filter", "created_at", "published_at"]


def _num(tags: dict, key: str):
    try:
        v = float(tags.get(key))
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def card_row(alias: str, version, tags: dict, created_ms, now: dt.datetime, model_name: str = "skywatch.ml.eta_touchdown") -> dict:
    if alias not in ALIASES:
        raise ValueError(f"alias must be one of {ALIASES}, got {alias!r}")
    created = dt.datetime.fromtimestamp(created_ms / 1000, dt.timezone.utc).replace(tzinfo=None) if created_ms else None
    return {"alias": alias, "model_version": int(version), "model_name": model_name,
            "test_mae_min": _num(tags, "test_mae_min"), "baseline_mae_min": _num(tags, "baseline_mae_min"),
            "gate_verdict": tags.get("gate_verdict"), "gate_holdout_date": tags.get("gate_holdout_date"), "test_date": tags.get("test_date"),
            "day_filter": tags.get("day_filter"), "created_at": created, "published_at": now}
