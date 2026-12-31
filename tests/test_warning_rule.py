import datetime as dt

import pytest

from lib import warning_rule as wr

T0 = dt.datetime(2026, 12, 2, 12, 0)
AAR = 60                                  # capacity 15 per 15-minute bin


def at(minutes):
    return T0 + dt.timedelta(minutes=minutes)


def run(scored_min, means, q90s=None, n_bins=None):
    q90s = q90s or [m + 1 for m in means]
    bins = [{"bin_start": at(scored_min + 15 * i), "mean": m, "q90": q} for i, (m, q) in enumerate(zip(means, q90s))]
    return {"scored_at": at(scored_min), "bins": bins}


# ------------------------------------------------------------------------------------------------ evaluate
def test_capacity_per_bin_is_aar_over_four_and_rejects_nonsense():
    assert wr.capacity_per_bin(60) == 15 and wr.capacity_per_bin(90) == 22.5
    for bad in (0, -5, float("nan")):
        with pytest.raises(ValueError):
            wr.capacity_per_bin(bad)


def test_two_bins_over_is_a_warning_one_is_only_a_watch():
    two = wr.evaluate(run(0, [16, 17, 5, 5]), at(0), AAR)
    one = wr.evaluate(run(0, [16, 5, 5, 5]), at(0), AAR)
    assert two["state"] == wr.WARN and two["n_over"] == 2 and two["first_over_bin"] == at(0)
    assert one["state"] == wr.WATCH and one["n_over"] == 1


def test_equal_to_capacity_is_not_over_and_q90_alone_is_only_a_watch():
    assert wr.evaluate(run(0, [15, 15, 15, 15], [15, 15, 15, 15]), at(0), AAR)["state"] == wr.OK    # strict >
    r = wr.evaluate(run(0, [10, 10, 10, 10], [16, 10, 10, 10]), at(0), AAR)
    assert r["state"] == wr.WATCH and r["n_at_risk"] == 1 and r["n_over"] == 0


def test_ok_needs_every_window_bin_to_be_clear_even_at_q90():
    assert wr.evaluate(run(0, [5, 5, 5, 5]), at(0), AAR)["state"] == wr.OK


def test_only_the_first_hour_counts():
    r = wr.evaluate(run(0, [5, 5, 5, 5, 20, 20, 20, 20]), at(0), AAR)
    assert r["state"] == wr.OK and len(r["window_bins"]) == 4


def test_a_stale_forecast_never_says_ok_and_never_warns():
    old = run(0, [20, 20, 20, 20])
    assert wr.evaluate(old, at(31), AAR)["state"] == wr.STALE          # even though it looks like an overload
    assert wr.evaluate(old, at(30), AAR)["state"] == wr.WARN           # exactly at the limit is still fresh
    assert wr.evaluate(run(0, [1, 1, 1, 1]), at(31), AAR)["state"] == wr.STALE


def test_no_run_or_no_bins_is_no_forecast_and_a_future_run_is_an_error():
    assert wr.evaluate(None, at(0), AAR)["state"] == wr.NO_FORECAST
    assert wr.evaluate({"scored_at": at(0), "bins": []}, at(0), AAR)["state"] == wr.NO_FORECAST
    with pytest.raises(ValueError):
        wr.evaluate(run(10, [1, 1, 1, 1]), at(0), AAR)


# --------------------------------------------------------------------------------------------- should_notify
def test_notify_once_when_a_warning_starts_and_never_again_while_it_stays_on():
    """Decision 2026-12-31 (user): the 30-minute reminder is dropped (Gate B: the reminder email never arrived). One message per warning."""
    assert wr.should_notify(wr.OK, wr.WARN)
    assert wr.should_notify(None, wr.WARN)
    assert not wr.should_notify(wr.WARN, wr.WARN)                        # still on: no reminder, however long
    assert not hasattr(wr, "COOLDOWN_MIN")                               # the cooldown value is gone, not just unused


def test_a_warning_that_ends_and_starts_again_notifies_again():
    assert wr.should_notify(wr.WATCH, wr.WARN) and wr.should_notify(wr.OK, wr.WARN)


def test_only_a_warning_ever_notifies():
    for s in (wr.WATCH, wr.OK, wr.STALE, wr.NO_FORECAST):
        assert not wr.should_notify(wr.WARN, s) and not wr.should_notify(wr.OK, s)


def test_a_warning_after_a_stale_gap_notifies_again():
    assert wr.should_notify(wr.STALE, wr.WARN)


# ------------------------------------------------------------------------------------------------- judge
def note(at_min, first_min=0):
    base = at(at_min)
    return wr.Notification(base, tuple(at(at_min + 15 * i) for i in range(1, 5)), at(at_min + 15))


def test_a_warning_is_true_when_a_later_window_bin_really_went_over():
    actual = {at(15): 16, at(30): 3, at(45): 3, at(60): 3}
    j = wr.judge([note(0)], actual, AAR)
    assert (j["true"], j["false"], j["unjudged"]) == (1, 0, 0) and j["precision"] == 1.0


def test_a_warning_is_false_when_every_window_bin_is_counted_and_none_over():
    actual = {at(15): 15, at(30): 3, at(45): 3, at(60): 3}              # 15 equals capacity: not over
    j = wr.judge([note(0)], actual, AAR)
    assert (j["true"], j["false"]) == (0, 1) and j["precision"] == 0.0 and j["recall"] is None


def test_a_missing_count_makes_it_unjudged_not_false():
    j = wr.judge([note(0)], {at(15): 3, at(30): 3}, AAR)                # bins 45 and 60 have no count
    assert (j["false"], j["unjudged"]) == (0, 1) and j["precision"] is None


def test_an_overload_before_the_warning_does_not_make_it_true():
    actual = {at(0): 20, at(15): 3, at(30): 3, at(45): 3, at(60): 3}   # bin 0 is not after the notification
    j = wr.judge([note(0)], actual, AAR)
    assert j["true"] == 0 and j["false"] == 1


def test_missed_and_caught_overloads_and_false_per_day():
    actual = {at(15): 16, at(120): 20, at(135): 3, at(150): 3, at(165): 3, at(180): 3, at(30): 3, at(45): 3, at(60): 3}
    j = wr.judge([note(0), note(200)], actual, AAR, days=2)
    assert j["n_overloads"] == 2 and j["caught"] == 1 and j["missed"] == 1 and j["recall"] == 0.5
    assert (j["true"], j["false"], j["unjudged"]) == (1, 0, 1)
    assert j["false_per_day"] == j["false"] / 2


def test_no_days_means_no_rate():
    assert wr.judge([], {}, AAR)["false_per_day"] is None
    assert wr.judge([], {}, AAR, days=0)["false_per_day"] is None


# ------------------------------------------------------------------------------------------------ replay
def overload_runs():
    """Quiet, then an overload that builds at minute 60..120, then quiet. One forecast run every 15 minutes."""
    shape = {0: [5] * 8, 15: [5] * 8, 30: [6, 7, 8, 9, 9, 9, 9, 9], 45: [8, 14, 17, 18, 17, 9, 9, 9],
             60: [17, 18, 17, 9, 9, 9, 9, 9], 75: [18, 17, 9, 9, 9, 9, 9, 9], 90: [17, 9, 9, 9, 9, 9, 9, 9],
             105: [9] * 8, 120: [5] * 8}
    return [run(m, means) for m, means in shape.items()]


def overload_actuals():
    return {at(m): (18 if 75 <= m <= 90 else 5) for m in range(0, 240, 15)}


def test_replay_of_an_injected_overload_warns_once_at_the_first_run():
    out = wr.replay(overload_runs(), overload_actuals(), AAR, days=1)
    j = out["judged"]
    # minute 45: first run with 2 bins over; minutes 60 and 75 still warn (no reminder); minute 90 has only 1 bin over (a watch): the warning ends.
    assert [n.at for n in out["notifications"]] == [at(45)]
    assert [s for t, s in out["states"] if t == at(90)] == [wr.WATCH]
    assert j["true"] == 1 and j["false"] == 0 and j["n_overloads"] == 2 and j["caught"] == 2 and j["recall"] == 1.0   # one message covers both overloaded bins


def test_replay_on_a_quiet_day_sends_nothing():
    quiet = [run(m, [5] * 8) for m in range(0, 240, 15)]
    out = wr.replay(quiet, {at(m): 5 for m in range(0, 480, 15)}, AAR, days=1)
    assert out["notifications"] == [] and out["judged"]["false"] == 0 and out["judged"]["recall"] is None


def test_replay_a_long_warning_sends_one_message_only():
    runs = [run(m, [20] * 8) for m in range(0, 100, 15)]               # warn at 0, 15, ..., 90
    out = wr.replay(runs, {}, AAR)
    assert [n.at for n in out["notifications"]] == [at(0)]


def test_replay_a_warning_that_ends_and_returns_sends_a_second_message():
    runs = [run(0, [20] * 8), run(15, [20] * 8), run(30, [5] * 8), run(45, [20] * 8)]
    out = wr.replay(runs, {}, AAR)
    assert [n.at for n in out["notifications"]] == [at(0), at(45)]


def test_replay_states_show_stale_and_orders_runs_by_time():
    runs = [run(30, [5] * 4), run(0, [5] * 4)]
    out = wr.replay(runs, {}, AAR)
    assert [t for t, _ in out["states"]] == [at(0), at(30)]


def test_a_forecast_that_is_always_over_gives_many_false_alarms_when_nothing_arrives():
    runs = [run(m, [20] * 8) for m in range(0, 200, 15)]
    out = wr.replay(runs, {at(m): 4 for m in range(0, 400, 15)}, AAR, days=1)
    assert out["judged"]["true"] == 0 and out["judged"]["false"] == len(out["notifications"]) > 0


def test_a_window_bin_at_or_before_the_warning_never_counts_for_it():
    # the window includes bin 0 (already over when the warning went out at minute 0) and bin 15 (quiet)
    early = wr.Notification(at(0), (at(0), at(15)), at(0))
    j = wr.judge([early], {at(0): 20, at(15): 3}, AAR)
    assert (j["true"], j["false"]) == (0, 1)                 # bin 0 is not "later": the warning came too late for it
    assert j["n_overloads"] == 1 and j["caught"] == 0 and j["missed"] == 1


def test_an_overload_only_counts_as_caught_by_a_warning_sent_before_it():
    late = wr.Notification(at(30), (at(15), at(30), at(45)), at(45))
    j = wr.judge([late], {at(15): 20, at(30): 3, at(45): 3}, AAR)
    assert j["caught"] == 0 and j["missed"] == 1             # the overload at 15 came before the warning at 30
    ok = wr.judge([late], {at(15): 3, at(30): 3, at(45): 20}, AAR)
    assert ok["caught"] == 1 and ok["true"] == 1
