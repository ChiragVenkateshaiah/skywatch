import datetime as dt

import pytest

from lib import warning_inputs as wi
from lib import warning_rule as wr

T0 = dt.datetime(2026, 12, 2, 12, 0)


def at(m):
    return T0 + dt.timedelta(minutes=m)


def row(scored, step, mean, q90=None, bin_start=None):
    return {"scored_at": at(scored), "bin_start_ts": bin_start or at(scored + 15 * step), "horizon_step": step,
            "predicted_mean": mean, "predicted_q90": (None if mean is None else mean + 1) if q90 is None else q90}


# ------------------------------------------------------------------------------------------ build_runs
def test_rows_become_one_run_per_scored_at_in_horizon_order():
    rows = [row(15, 1, 7), row(0, 1, 2), row(0, 0, 1), row(15, 0, 6)]       # unsorted on purpose
    runs = wi.build_runs(rows)
    assert [r["scored_at"] for r in runs] == [at(0), at(15)]
    assert runs[0]["bins"] == [{"bin_start": at(0), "mean": 1, "q90": 2}, {"bin_start": at(15), "mean": 2, "q90": 3}]
    assert [b["mean"] for b in runs[1]["bins"]] == [6, 7]


def test_empty_input_gives_no_runs():
    assert wi.build_runs([]) == []


def test_a_gap_in_horizon_steps_cuts_the_run_there_not_shifts_the_window():
    runs = wi.build_runs([row(0, 0, 1), row(0, 1, 2), row(0, 3, 99)])      # step 2 missing
    assert [b["mean"] for b in runs[0]["bins"]] == [1, 2]


def test_run_that_does_not_start_at_step_zero_has_no_bins():
    assert wi.build_runs([row(0, 1, 5)])[0]["bins"] == []


def test_null_mean_is_a_gap_and_null_q90_falls_back_to_mean():
    runs = wi.build_runs([row(0, 0, 1), row(0, 1, None), row(0, 2, 9)])
    assert [b["mean"] for b in runs[0]["bins"]] == [1]
    r = row(0, 0, 4)
    r["predicted_q90"] = None
    assert wi.build_runs([r])[0]["bins"][0]["q90"] == 4


def test_duplicate_step_in_one_run_is_refused():
    with pytest.raises(ValueError, match="duplicate"):
        wi.build_runs([row(0, 0, 1), row(0, 0, 2)])


def test_timezone_aware_timestamps_are_refused():
    bad = row(0, 0, 1)
    bad["scored_at"] = bad["scored_at"].replace(tzinfo=dt.timezone.utc)
    with pytest.raises(ValueError, match="naive"):
        wi.build_runs([bad])


def test_built_runs_feed_replay_and_warn_on_an_overload():
    rows = [row(0, i, m) for i, m in enumerate([16, 17, 5, 5])]
    out = wr.replay(wi.build_runs(rows), {}, 60)
    assert [s for _, s in out["states"]] == [wr.WARN] and len(out["notifications"]) == 1


# ------------------------------------------------------------------------------------ build_actual_by_bin
def test_touchdowns_are_counted_in_their_15_minute_bin():
    tds = [at(1), at(14), at(15), at(29) + dt.timedelta(seconds=59)]
    assert wi.build_actual_by_bin(tds) == {at(0): 2, at(15): 2}


def test_bin_without_data_is_absent_not_zero():
    out = wi.build_actual_by_bin([at(0), at(45)])
    assert at(15) not in out and at(30) not in out and out == {at(0): 1, at(45): 1}


def test_declared_covered_day_fills_empty_bins_with_zero():
    day = T0.date()
    out = wi.build_actual_by_bin([at(0), at(0)], covered_days=[day])
    assert len(out) == 96 and out[at(0)] == 2 and out[at(15)] == 0
    assert out[dt.datetime(2026, 12, 2, 0, 0)] == 0 and out[dt.datetime(2026, 12, 2, 23, 45)] == 0
    assert dt.datetime(2026, 12, 3, 0, 0) not in out


def test_touchdowns_on_uncovered_days_stay_sparse_beside_covered_days():
    other = dt.datetime(2026, 12, 5, 9, 7)
    out = wi.build_actual_by_bin([at(0), other], covered_days=[T0.date()])
    assert out[dt.datetime(2026, 12, 5, 9, 0)] == 1 and len(out) == 96 + 1


def test_covered_days_accepts_datetimes_and_strings_as_dates():
    assert len(wi.build_actual_by_bin([], covered_days=["2026-12-02"])) == 96


def test_touchdown_timezone_aware_is_refused_and_empty_gives_empty():
    with pytest.raises(ValueError, match="naive"):
        wi.build_actual_by_bin([T0.replace(tzinfo=dt.timezone.utc)])
    assert wi.build_actual_by_bin([]) == {}


def test_none_touchdown_is_skipped():
    assert wi.build_actual_by_bin([None, at(0)]) == {at(0): 1}


def test_sparse_actuals_leave_replay_unjudged_not_false():
    rows = [row(0, i, m) for i, m in enumerate([16, 17, 5, 5])]
    out = wr.replay(wi.build_runs(rows), wi.build_actual_by_bin([]), 60)
    assert out["judged"]["unjudged"] == 1 and out["judged"]["false"] == 0
    full = wr.replay(wi.build_runs(rows), wi.build_actual_by_bin([], covered_days=[T0.date()]), 60)
    assert full["judged"]["false"] == 1 and full["judged"]["unjudged"] == 0


def test_zone_aware_bin_start_is_refused_too():
    bad = row(0, 0, 1)
    bad["bin_start_ts"] = bad["bin_start_ts"].replace(tzinfo=dt.timezone.utc)
    with pytest.raises(ValueError, match="naive"):
        wi.build_runs([bad])


def test_covered_day_given_as_datetime_or_date_covers_that_date():
    assert len(wi.build_actual_by_bin([], covered_days=[dt.datetime(2026, 12, 2, 17, 30)])) == 96
    assert len(wi.build_actual_by_bin([], covered_days=[dt.date(2026, 12, 2)])) == 96
