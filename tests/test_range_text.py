import math

from lib import range_text as rt


def test_half_up_not_bankers():
    assert [rt.half_up(x) for x in (0.5, 1.5, 2.5, 3.5, 2.4, 2.6)] == [1, 2, 3, 4, 2, 3]


def test_eta_text_with_a_range():
    assert rt.eta_text(13.2, 10.9, 15.5) == "13 min (11–16)"
    assert rt.eta_text(1.2, 0.0, 3.5) == "1 min (0–4)"          # a clipped low end is shown as 0


def test_eta_text_without_a_usable_range_is_the_plain_eta():
    for lo, hi in ((None, None), (math.nan, 5.0), (2.0, math.nan), (math.inf, 5.0), (6.0, 5.0), ("a", 5.0)):
        assert rt.eta_text(13.2, lo, hi) == "13 min"
    assert rt.eta_text(13.2) == "13 min"


def test_eta_text_missing_eta():
    assert rt.eta_text(None, 1.0, 2.0) == "—" and rt.eta_text(math.nan) == "—"


def test_range_ints():
    assert rt.range_ints(10.9, 15.5) == (11, 16)
    assert rt.range_ints(5.0, 5.0) == (5, 5)
    assert rt.range_ints(None, 1.0) is None
