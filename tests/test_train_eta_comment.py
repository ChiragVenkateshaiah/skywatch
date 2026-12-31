"""The train_eta markdown must describe what the code does: every day except the test day trains (not 'before')."""
from pathlib import Path

TEXT = (Path(__file__).resolve().parents[1] / "src" / "train_eta.py").read_text()


def test_the_wrong_phrases_are_gone():
    low = TEXT.lower()
    assert "everything before the test day" not in low
    assert "earlier backfill days" not in low
    assert "time-based" not in low


def test_the_text_says_what_the_code_does():
    assert "Every day except the test day trains" in TEXT


def test_the_split_code_is_unchanged():
    lines = [ln.strip() for ln in TEXT.splitlines()]
    for code in ("test_date = pd.Timestamp(TEST_DATE).date()", "is_test = pdf.obs_date == test_date",
                 "train_pool = pdf[~is_test].copy()", "test = pdf[is_test].copy()"):
        assert lines.count(code) == 1, code
    i = lines.index("train_pool = pdf[~is_test].copy()")
    assert lines[i - 1] == "is_test = pdf.obs_date == test_date" and lines[i + 1] == "test = pdf[is_test].copy()"
