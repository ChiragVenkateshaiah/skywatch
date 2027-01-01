"""The caption under the map says what the range the user sees really is (docs/RANGE_BANDS_PLAN.md section 4). Written before the code.

Two worlds: one fixed margin (today), or a margin per distance band (after the bands are written). The text follows the widths actually shown,
so it is true in either world and can deploy before or after the bands. Numbers in it come from the data, never from a constant.
"""
import math

import numpy as np
import pytest

from lib import range_text as rt

NAN = float("nan")


# --------------------------------------------------------------------------------------------------------- one fixed margin
def test_a_fixed_margin_says_fixed_keeps_the_overall_claim_and_warns_about_far_aircraft():
    t = rt.caption_for([2.2765] * 30)
    assert t == rt.CAPTION
    assert "fixed margin" in t and "About 8 in 10" in t and "overall" in t and "more than about 15 minutes out" in t
    assert "days the model had not seen" in t and "±" in t


OLD = ("Range = prediction ± a margin set from the model's past errors. About 8 in 10 landings fall inside it "
       "(measured on days the model had not seen).")


def test_the_old_wording_that_was_wrong_for_far_aircraft_is_gone():
    assert rt.CAPTION != OLD and "a margin set from" not in rt.CAPTION and "(measured on days the model had not seen)." not in rt.CAPTION.split("overall")[0]


def test_tiny_differences_in_float_widths_still_count_as_one_fixed_margin():
    assert rt.caption_for([2.2765, 2.2765000001, 2.2765]) == rt.CAPTION


# ----------------------------------------------------------------------------------------------------------- bands
def test_varying_widths_say_the_margin_grows_with_distance_and_quote_the_smallest_and_largest_shown():
    t = rt.caption_for([0.79, 1.48, 2.31, 2.99, 0.79, 2.99])
    assert "grows with how far out" in t and "±0.8 min" in t and "±3.0 min" in t
    assert "fixed" not in t and "at every distance" in t and "aims at" in t and "days the model had not seen" in t


def test_the_numbers_follow_the_data_and_are_not_constants():
    a, b = rt.caption_for([1.0, 3.0]), rt.caption_for([0.5, 5.5])
    assert "±1.0 min" in a and "±3.0 min" in a and "±0.5 min" in b and "±5.5 min" in b


def test_bands_make_no_promise_beyond_what_was_checked():
    t = rt.caption_for([0.79, 2.99])
    assert "guarantee" not in t.lower() and "always" not in t.lower() and "8 in 10 landings fall inside it at every distance." not in t   # it aims, it does not promise


# ------------------------------------------------------------------------------------------- missing data is not a caption
def test_no_widths_or_only_missing_ones_means_no_caption():
    assert rt.caption_for([]) is None and rt.caption_for(None) is None
    assert rt.caption_for([NAN, None, NAN]) is None
    assert rt.caption_for(np.array([np.nan, np.nan])) is None


def test_missing_widths_among_real_ones_are_ignored_not_read_as_zero():
    assert rt.caption_for([NAN, 2.2765, None, 2.2765]) == rt.CAPTION                      # a NaN must not make a fixed margin look like a band
    assert "±0.8 min" in rt.caption_for([NAN, 0.79, 2.99])


def test_non_positive_or_infinite_widths_are_not_shown_as_a_margin():
    assert rt.caption_for([0.0, -1.0, math.inf]) is None
    assert rt.caption_for([0.0, 2.0, 2.0]) == rt.CAPTION


def test_a_pandas_series_and_numpy_array_work_like_a_list():
    import pandas as pd
    assert rt.caption_for(pd.Series([0.79, 2.99, np.nan])) == rt.caption_for([0.79, 2.99])
    assert rt.caption_for(np.array([1.0, 1.0])) == rt.CAPTION


@pytest.mark.parametrize("bad", ["2.0", [["a"]], object()])
def test_a_value_that_is_not_a_number_never_crashes_the_page(bad):
    assert rt.caption_for([bad, 2.0, 2.0]) in (rt.CAPTION, None)


# ------------------------------------------------------------------------------------- the App uses it, only when there is a range
def test_the_app_builds_the_caption_from_the_widths_it_shows_and_only_when_a_range_exists():
    from pathlib import Path
    common = (Path(__file__).resolve().parents[1] / "app" / "common.py").read_text()
    assert 'range_text.caption_for(md["halfwidth_min"])' in common and 'md["eta_lo_min"].notna().any()' in common
    assert "range_text.CAPTION" not in common                                                # no fixed text that could disagree with the data
    i = common.index('md["eta_lo_min"].notna().any()')
    assert "caption_for(" in common[i:i + 400] and "if cap" in common[i:i + 400]               # a None caption writes nothing


def test_booleans_are_not_widths():
    assert rt.caption_for([True, False]) is None
    assert rt.caption_for([True, 2.0, 2.0]) == rt.CAPTION                     # True must not read as a 1.0-minute margin and turn this into "bands"


def test_the_smallest_and_largest_widths_are_found_whatever_the_order():
    t = rt.caption_for([2.99, 0.79, 1.48, 2.31])                              # not sorted: first is not the smallest, last is not the largest
    assert "±0.8 min" in t and "±3.0 min" in t
    t2 = rt.caption_for([1.48, 2.99, 0.79, 2.31, 1.0])
    assert "±0.8 min" in t2 and "±3.0 min" in t2


def test_the_quoted_margins_round_half_up_not_half_even():
    assert "±0.3 min" in rt.caption_for([0.25, 3.0])                           # 0.25 -> 0.3 (Python's own format gives 0.2)
    assert rt.half_up_1(0.25) == "0.3" and rt.half_up_1(1.24) == "1.2" and rt.half_up_1(2.99) == "3.0"
