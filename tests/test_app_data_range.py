"""app/data.py latest_predictions(): the range columns, and the fallback for a table without them.
The Databricks client is replaced by a stub, so nothing here touches a workspace."""
import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pandas as pd
import pytest

APP_DATA = Path(__file__).resolve().parents[1] / "app" / "data.py"


@pytest.fixture
def data(monkeypatch):
    """Load app/data.py with the Databricks SDK stubbed (the SDK is an App dependency, not a dev one)."""
    monkeypatch.setenv("SKYWATCH_WAREHOUSE_ID", "w")
    sdk = ModuleType("databricks.sdk")
    sdk.WorkspaceClient = lambda *a, **k: SimpleNamespace()
    svc = ModuleType("databricks.sdk.service.sql")
    svc.StatementParameterListItem = svc.StatementState = object
    for name, mod in (("databricks", ModuleType("databricks")), ("databricks.sdk", sdk),
                      ("databricks.sdk.service", ModuleType("databricks.sdk.service")),
                      ("databricks.sdk.service.sql", svc)):
        monkeypatch.setitem(sys.modules, name, mod)
    spec = importlib.util.spec_from_file_location("app_data_under_test", APP_DATA)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_selects_the_range_columns(data, monkeypatch):
    seen = []
    monkeypatch.setattr(data, "query", lambda sql: seen.append(sql) or pd.DataFrame({"x": [1]}))
    data.latest_predictions()
    assert len(seen) == 1 and "eta_lo_min, eta_hi_min, halfwidth_min" in seen[0]


def test_old_table_without_the_columns_falls_back_to_nan_range(data, monkeypatch):
    calls = []

    def fake(sql):
        calls.append(sql)
        if "eta_lo_min" in sql:
            raise RuntimeError("query failed (FAILED): [UNRESOLVED_COLUMN] eta_lo_min cannot be resolved")
        return pd.DataFrame({"callsign": ["A"], "predicted_eta_min": [5.0]})

    monkeypatch.setattr(data, "query", fake)
    df = data.latest_predictions()
    assert len(calls) == 2 and "eta_lo_min" not in calls[1]
    assert df["eta_lo_min"].isna().all() and df["eta_hi_min"].isna().all() and df["halfwidth_min"].isna().all()


def test_other_failures_are_raised_not_retried(data, monkeypatch):
    calls = []

    def fake(sql):
        calls.append(sql)
        raise RuntimeError("query failed (FAILED): warehouse is stopped")

    monkeypatch.setattr(data, "query", fake)
    with pytest.raises(RuntimeError, match="warehouse"):
        data.latest_predictions()
    assert len(calls) == 1


def test_dashboard_tooltip_and_caption_use_the_shared_formatter():
    """common.py (the shared map) is Streamlit code and cannot run here; pin that it uses range_text (a copy of src/lib)."""
    text = (APP_DATA.parent / "common.py").read_text()
    import re
    assert re.search(r"^from lib import .*\brange_text\b", text, re.M)
    assert 'range_text.eta_text(r["predicted_eta_min"], r["eta_lo_min"], r["eta_hi_min"])' in text
    assert "range_text.caption_for(" in text and 'md["eta_lo_min"].notna().any()' in text   # caption only when a range exists
