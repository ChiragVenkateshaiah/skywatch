"""Day selection for the daily adsb.lol ingest (scripts/ingest_adsblol_daily.py). Pure logic, written before the code."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ingest_adsblol_daily as ing  # noqa: E402

D = lambda s: dt.date.fromisoformat(s)


def test_tags_to_days_keeps_only_prod_and_staging_days_and_parses_the_date():
    tags = ["v2026.12.07-planes-readsb-prod-0", "v2026.12.07-planes-readsb-staging-0", "v2026.12.07-planes-readsb-mlatonly-0", "v2026.12.08-planes-readsb-staging-0", "junk"]
    got = ing.tags_to_days(tags)
    assert got == {D("2026-12-07"): {"prod", "staging"}, D("2026-12-08"): {"staging"}}


def test_pick_days_is_newest_first_skips_loaded_and_respects_the_window_and_count():
    avail = {D(f"2026-11-{d:02d}"): {"prod"} for d in range(1, 31)}
    loaded = {D("2026-11-30"), D("2026-11-29"), D("2026-11-27")}
    got = ing.pick_days(avail, loaded, n=3, latest=D("2026-11-30"), earliest=D("2026-11-01"))
    assert got == [D("2026-11-28"), D("2026-11-26"), D("2026-11-25")]
    assert ing.pick_days(avail, loaded, n=5, latest=D("2026-11-05"), earliest=D("2026-11-03")) == [D("2026-11-05"), D("2026-11-04"), D("2026-11-03")]
    assert ing.pick_days(avail, set(avail), n=7, latest=D("2026-11-30"), earliest=D("2026-11-01")) == []


def test_pick_days_ignores_days_without_a_usable_variant():
    avail = {D("2026-11-05"): {"mlatonly"}, D("2026-11-04"): {"prod"}}
    assert ing.pick_days(avail, set(), n=5, latest=D("2026-11-30"), earliest=D("2026-11-01")) == [D("2026-11-04")]


def test_choose_variant_prefers_the_larger_archive_and_rejects_a_tiny_one():
    assert ing.choose_variant({"prod": 3.0e9, "staging": 2.9e9}) == "prod"
    assert ing.choose_variant({"prod": 0.4e9, "staging": 3.0e9}) == "staging"      # a much smaller prod means prod was down
    assert ing.choose_variant({"prod": 0.4e9}) is None                              # under the 0.5 GB floor: probably a partial day
    assert ing.choose_variant({"prod": 3.0e9}) == "prod"
    assert ing.choose_variant({}) is None


def test_cap_reached_is_inclusive_and_uses_gigabytes():
    assert ing.cap_reached(3.0e9, 3.0) is True
    assert ing.cap_reached(2.99e9, 3.0) is False


def test_choose_variant_threshold_prod_wins_unless_under_80_percent_of_the_best():
    assert ing.choose_variant({"prod": 2.4e9, "staging": 3.0e9}) == "prod"          # exactly 80 %: prod is kept
    assert ing.choose_variant({"prod": 1.0e9, "staging": 3.0e9}) == "staging"
