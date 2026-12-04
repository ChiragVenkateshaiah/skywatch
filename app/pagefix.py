"""Workaround for a Streamlit 1.38 bug in apps that use `st.navigation` (the App's Streamlit is
pinned to the Apps base image, 1.38.0).

A widget's id includes the *active page hash*. In the first run after a page switch, 1.38 can
report the wrong hash there (the main script's, or an empty one, depending on the session),
and in the next run the page's own. So a one-time value such as a `st.chat_input` question (or
a button click) is sent under the id of the first run, matches no widget in the second run, and
is dropped: the question vanishes and nothing runs. Seen 2026-12-04 on a freshly started App:
the chat input had id ...2976643a8 on the first render and ...155279c08 after Enter
(docs/LESSONS.md).

`align_page_hash("chat")` makes every run use the page's own hash, which Streamlit defines as
the MD5 of the page's url path. Call it at the top of each page AND again right before the
widget that takes input (st.chat_input, st.button): on a freshly started App one call at the top
was not enough (0 of 4 fresh starts worked; with the second call 3 of 3 did). It does nothing when the hash is already right, and it never raises (a newer Streamlit may not
need it or may not have these names), so it is safe to leave in.
"""

from __future__ import annotations

import hashlib


def page_hash(url_path: str) -> str:
    """Streamlit's own page hash for a page: the MD5 of its url path (st.Page._script_hash)."""
    return hashlib.md5(url_path.encode("utf-8")).hexdigest()


def _ctx():
    from streamlit.runtime.scriptrunner import get_script_run_ctx   # lazy: tests run without Streamlit
    return get_script_run_ctx()


def align_page_hash(url_path: str) -> bool:
    """Set the active page hash to this page's. True when something was changed."""
    ctx = _ctx()
    want = page_hash(url_path)
    try:
        if ctx is None or ctx.active_script_hash == want:
            return False
        ctx.pages_manager.set_active_script_hash(want)            # MPA v2 (st.navigation) state
        if ctx.active_script_hash != want:                        # v1 state ignores that call
            ctx.pages_manager.set_current_page_script_hash(want)
    except AttributeError:
        return False
    return True
