"""app/pagefix.py: make every run use the page's own hash (Streamlit 1.38 bug)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import pagefix  # noqa: E402

CHAT = pagefix.page_hash("chat")


def test_page_hash_is_the_md5_of_the_url_path_as_streamlit_logged_it():
    assert CHAT.startswith("aa8af3eb")   # seen in the App's log for the chat page


class _V2:   # st.navigation state: set_active_script_hash works
    def __init__(self, active):
        self.active, self.current = active, None

    def set_active_script_hash(self, h):
        self.active = h

    def set_current_page_script_hash(self, h):
        self.current = h


class _V1(_V2):   # first-run state: set_active_script_hash is ignored, current_page_hash decides
    def set_active_script_hash(self, h):
        pass

    def set_current_page_script_hash(self, h):
        self.current = self.active = h


class _Ctx:
    def __init__(self, pm):
        self.pages_manager = pm

    @property
    def active_script_hash(self):
        return self.pages_manager.active


def _run(monkeypatch, ctx):
    monkeypatch.setattr(pagefix, "_ctx", lambda: ctx)
    return pagefix.align_page_hash("chat")


def test_a_wrong_or_empty_active_hash_is_set_in_v2_state(monkeypatch):
    for before in ("3f41e546", ""):
        ctx = _Ctx(_V2(before))
        assert _run(monkeypatch, ctx) is True and ctx.active_script_hash == CHAT
        assert ctx.pages_manager.current is None


def test_v1_state_falls_back_to_the_current_page_hash(monkeypatch):
    ctx = _Ctx(_V1(""))
    assert _run(monkeypatch, ctx) is True and ctx.active_script_hash == CHAT


def test_nothing_changes_when_the_hash_is_right(monkeypatch):
    ctx = _Ctx(_V2(CHAT))
    assert _run(monkeypatch, ctx) is False and ctx.pages_manager.current is None


def test_no_context_or_an_unknown_streamlit_api_is_a_no_op(monkeypatch):
    assert _run(monkeypatch, None) is False

    class _Bare:
        pass
    assert _run(monkeypatch, _Bare()) is False
