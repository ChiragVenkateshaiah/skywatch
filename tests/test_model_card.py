"""Model card helpers (docs/APP_REDESIGN_PLAN.md, stage 2). Pure: the registry call is in the notebook. Written before the code."""
import datetime as dt

import pytest

from lib import app_view as av
from lib import model_card as mc

NOW = dt.datetime(2026, 12, 31, 12, 0, 0)
TAGS = {"test_mae_min": "1.139", "baseline_mae_min": "5.847", "gate_verdict": "PASS", "gate_holdout_date": "2026-09-01", "test_date": "2026-09-01"}


# ------------------------------------------------------------------------------------------------ the published row
def test_card_row_reads_the_tags_as_numbers_and_keeps_the_text_ones():
    r = mc.card_row("champion", 9, TAGS, 1_790_000_000_000, NOW)
    assert r["alias"] == "champion" and r["model_version"] == 9 and r["test_mae_min"] == 1.139 and r["baseline_mae_min"] == 5.847
    assert r["gate_verdict"] == "PASS" and r["test_date"] == "2026-09-01" and r["day_filter"] is None
    assert r["published_at"] == NOW and isinstance(r["created_at"], dt.datetime)


def test_a_missing_or_unreadable_tag_is_none_never_zero_or_a_guess():
    r = mc.card_row("challenger", 12, {"test_mae_min": "nan", "baseline_mae_min": "oops"}, 1_790_000_000_000, NOW)
    assert r["test_mae_min"] is None and r["baseline_mae_min"] is None and r["gate_verdict"] is None
    assert mc.card_row("champion", 9, {}, 0, NOW)["created_at"] is None            # no creation time: None, not 1970
    for bad in ("inf", "-inf"):
        assert mc.card_row("champion", 9, {"test_mae_min": bad}, 1, NOW)["test_mae_min"] is None


def test_the_row_has_exactly_the_published_columns_in_order():
    assert list(mc.card_row("champion", 9, TAGS, 1, NOW)) == mc.COLUMNS
    assert mc.COLUMNS[:3] == ["alias", "model_version", "model_name"]


def test_an_alias_outside_champion_and_challenger_is_refused():
    with pytest.raises(ValueError):
        mc.card_row("staging", 9, TAGS, 1, NOW)


# --------------------------------------------------------------------------------------------- cards for the page
def rows():
    return [dict(mc.card_row("champion", 9, TAGS, 1_790_000_000_000, NOW)),
            dict(mc.card_row("challenger", 14, {"test_mae_min": "1.061", "baseline_mae_min": "5.847", "gate_verdict": "PASS", "day_filter": "all"}, 1_790_100_000_000, NOW))]


def test_model_cards_compute_the_improvement_over_the_baseline_and_order_champion_first():
    c = av.model_cards(list(reversed(rows())))
    assert [x["alias"] for x in c] == ["champion", "challenger"]
    assert c[0]["improvement_pct"] == 80.5 and c[1]["improvement_pct"] == 81.9          # (5.847 - 1.139) / 5.847, rounded to one decimal
    assert c[0]["version"] == 9 and c[0]["test_mae"] == 1.139 and c[1]["day_filter"] == "all"


def test_model_cards_cope_with_missing_numbers_and_nothing_at_all():
    r = rows()
    r[0]["test_mae_min"] = None
    c = av.model_cards(r)
    assert c[0]["improvement_pct"] is None and c[0]["test_mae"] is None
    assert av.model_cards([]) == [] and av.model_cards(None) == []


def test_improvement_never_divides_by_a_zero_baseline():
    r = rows()
    r[0]["baseline_mae_min"] = 0.0
    assert av.model_cards(r)[0]["improvement_pct"] is None


# ------------------------------------------------------------------------------------------- promotion history
def audit():
    return [{"applied": "false", "audited_at": "2026-12-30T10:36:54.044Z", "challenger_version": 14, "champion_version_before": 9, "gate_verdict": "PASS",
             "reasons": "overall MAE 1.061 vs champion 1.139 (+6.9%)"},
            {"applied": False, "audited_at": "2026-10-12T15:51:28.200Z", "challenger_version": 12, "champion_version_before": 9, "gate_verdict": "HOLD",
             "reasons": "overall MAE 1.268 vs champion 1.139 (-11.3%) | FAILS: worse than champion by more than the 1.0% noise band and short of the 2.0% improvement bar " + "x" * 200}]


def test_history_table_is_newest_first_with_readable_verdicts_and_short_reasons():
    t = av.history_table(list(reversed(audit())))
    assert list(t.columns) == ["When (UTC)", "Challenger", "Champion before", "Verdict", "Applied", "Reason"]
    assert list(t["When (UTC)"]) == ["2026-12-30 10:36", "2026-10-12 15:51"] and list(t["Challenger"]) == ["v14", "v12"]
    assert list(t["Verdict"]) == ["✅ PASS", "⛔ HOLD"] and list(t["Applied"]) == ["no", "no"]
    assert len(t.loc[1, "Reason"]) <= 160 and t.loc[1, "Reason"].endswith("…")


def test_history_applied_is_yes_only_for_a_true_flag_in_any_spelling():
    for v, want in (("true", "yes"), (True, "yes"), ("false", "no"), (False, "no"), (None, "no"), ("True", "yes")):
        r = audit()[:1]
        r[0]["applied"] = v
        assert av.history_table(r).loc[0, "Applied"] == want, v


def test_history_is_capped_and_empty_input_gives_an_empty_table_with_the_columns():
    many = audit() * 10
    assert len(av.history_table(many, n=5)) == 5
    e = av.history_table([])
    assert len(e) == 0 and list(e.columns) == ["When (UTC)", "Challenger", "Champion before", "Verdict", "Applied", "Reason"]


# ------------------------------------------------------------------------------------------------- range widths
def widths():
    return [{"model_version": 9, "halfwidth_min": 2.2765, "target_coverage": 0.8, "check_coverage": 0.7766, "check_days": "2026-10-01,2026-11-01,2026-12-01",
             "source": "champion_calibration", "created_at": "2026-12-14T13:39:00Z"}]


def test_the_range_table_shows_the_width_and_the_check_in_plain_numbers():
    t = av.range_table(widths())
    assert list(t.columns) == ["Model", "Half-width (min)", "Target", "Check coverage", "Check days", "Source", "Stored (UTC)"]
    assert t.loc[0, "Model"] == "v9" and t.loc[0, "Half-width (min)"] == 2.277 and t.loc[0, "Target"] == "80 %" and t.loc[0, "Check coverage"] == "77.7 %"
    assert t.loc[0, "Check days"] == "3" and t.loc[0, "Stored (UTC)"] == "2026-12-14"
    assert len(av.range_table([])) == 0


def test_range_status_says_when_the_live_model_has_no_width():
    ok = av.range_status(widths(), 9)
    assert ok["level"] == "ok" and "v9" in ok["text"]
    no = av.range_status(widths(), 14)
    assert no["level"] == "bad" and "v14" in no["text"] and "plain" in no["text"].lower()
    assert av.range_status(widths(), None)["level"] == "info"          # no live version known
    assert av.range_status([], 9)["level"] == "bad"
    assert av.range_status(None, 9)["level"] == "info" and "not readable" in av.range_status(None, 9)["text"]


def test_a_nonpositive_width_does_not_count_as_a_stored_width():
    bad = widths()
    bad[0]["halfwidth_min"] = 0
    assert av.range_status(bad, 9)["level"] == "bad"


def test_the_range_table_lists_the_newest_model_first():
    older, newer = widths()[0], dict(widths()[0], model_version=14, halfwidth_min=2.009)
    assert list(av.range_table([older, newer])["Model"]) == ["v14", "v9"]
