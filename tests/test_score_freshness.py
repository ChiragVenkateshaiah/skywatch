"""The freshness window of score_eta (docs/STALE_AIRCRAFT_PLAN.md). The notebook cannot run here: pin the value in every place it is set."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCORE = (ROOT / "src" / "score_eta.py").read_text()
EXPECTED = "1"


def test_the_notebook_default_and_its_fallback_are_one_minute():
    assert f'dbutils.widgets.text("freshness_min", "{EXPECTED}")' in SCORE
    fallback = re.search(r'STREAM, MODEL_NAME, ALIAS, MAX_DIST_NM, FRESHNESS_MIN = \(\s*"[^"]+", "[^"]+", "[^"]+", [\d.]+, (\d+),?\s*\)', SCORE)
    assert fallback and fallback.group(1) == EXPECTED, "the no-widgets fallback must match the widget default"


def test_every_dev_job_that_scores_passes_the_same_window():
    """The demo refresh passed 20 explicitly, which would have silently kept the old behaviour for the demo."""
    for name in ("skywatch.score.job.yml", "skywatch.demorefresh.job.yml"):
        text = (ROOT / "resources" / name).read_text()
        vals = re.findall(r'freshness_min:\s*"(\d+)"', text)
        assert vals == [EXPECTED], (name, vals)


def test_the_window_is_applied_to_the_latest_report_relative_to_the_newest_snapshot():
    """The filter stays on the newest snapshot of the whole table (so a quiet minute does not empty the run) and filters AFTER picking each aircraft's latest row."""
    assert "snapshot_ts >= (SELECT max(snapshot_ts) FROM {READ_STREAM}.gold_tracks)" in SCORE and "INTERVAL {FRESHNESS_MIN} MINUTES" in SCORE
    assert SCORE.index("row_number() OVER (PARTITION BY icao ORDER BY snapshot_ts DESC) AS rn") < SCORE.index("WHERE l.rn = 1 AND l.inbound_flag AND NOT l.is_grounded")


def test_the_irregularity_scorer_keeps_its_own_window_it_was_not_part_of_this_change():
    assert 'dbutils.widgets.text("freshness_min", "20")' in (ROOT / "src" / "score_irregularities.py").read_text()
