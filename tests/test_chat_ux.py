"""Pure helpers for the chat upgrades (docs/APP_REDESIGN_PLAN.md, stage 3). Written before the code."""
from types import SimpleNamespace as NS


from lib import app_view as av


def call(name, error=None, prefetched=False, args=None):
    return NS(name=name, error=error, prefetched=prefetched, args=args or {}, seconds=1.2, result={"row_count": 3})


def turn(q="Which aircraft lands next?", a="DAL3143 lands in 1 min.", calls=(), source="llm"):
    return NS(question=q, answer=a, calls=list(calls), source=source, check=NS(passed=source == "llm", reasons=[]))


def entry(t=None, as_of="2026-12-30T07:01:00Z", endpoint="databricks-llama-4-maverick", total=4.2, fb=None):
    return {"turn": t or turn(), "as_of": as_of, "endpoint": endpoint, "total_seconds": total, "turn_id": "abc"}


# ------------------------------------------------------------------------------------------------ citation chips
def test_chips_name_each_source_once_in_the_order_used_with_a_kind_label():
    cs = av.source_chips([call("next_arrivals", prefetched=True), call("ask_genie"), call("search_docs"), call("explain_eta"), call("next_arrivals")])
    assert [c["text"] for c in cs] == ["Live snapshot · next_arrivals", "Genie · ask_genie", "Docs · search_docs", "Model explanation · explain_eta"]
    assert all(c["level"] == "info" for c in cs)


def test_a_failed_tool_is_a_bad_chip_and_wins_over_an_earlier_good_call_of_the_same_name():
    cs = av.source_chips([call("ask_genie"), call("ask_genie", error="timeout")])
    assert len(cs) == 1 and cs[0]["level"] == "bad" and "failed" in cs[0]["text"].lower()


def test_an_unknown_tool_is_a_data_tool_and_no_calls_means_no_chips():
    assert av.source_chips([call("capacity_risk")])[0]["text"] == "Data tool · capacity_risk"
    assert av.source_chips([]) == [] and av.source_chips(None) == []


def test_chips_html_escapes_and_is_empty_without_chips():
    h = av.chips_html([{"text": "<b>x</b>", "level": "info"}])
    assert "&lt;b&gt;" in h and "sw-chip-info" in h and h.startswith('<div class="sw-chips')
    assert av.chips_html([]) == ""


# ----------------------------------------------------------------------------------------------------- transcript
def test_transcript_is_markdown_with_question_answer_sources_and_the_data_age():
    md = av.transcript_md([entry(turn(calls=[call("next_arrivals", prefetched=True)]))], "KATL", "2026-12-31 09:00")
    assert md.startswith("# SkyWatch chat transcript") and "KATL" in md and "2026-12-31 09:00" in md
    assert "**Q:** Which aircraft lands next?" in md and "DAL3143 lands in 1 min." in md
    assert "Sources: Live snapshot · next_arrivals" in md and "data as of 2026-12-30 07:01 UTC" in md and "checked against the tool results" in md


def test_a_fallback_answer_is_labelled_not_checked_and_no_sources_says_so():
    md = av.transcript_md([entry(turn(source="fallback"))], "KATL", "t")
    assert "not a checked answer" in md and "Sources: none" in md


def test_an_empty_conversation_exports_a_note_not_an_empty_file():
    assert "No questions were asked" in av.transcript_md([], "KATL", "t")


def test_transcript_never_contains_internal_ids_or_the_endpoint_name():
    md = av.transcript_md([entry()], "KATL", "t")
    assert "abc" not in md
    assert "databricks-llama" not in md and "turn_id" not in md


def test_transcript_filename_is_safe_and_dated():
    assert av.transcript_filename("KATL", "2026-12-31 09:00") == "skywatch_chat_KATL_2026-12-31_0900.md"
    assert av.transcript_filename("K/../A", "2026-12-31 09:00").startswith("skywatch_chat_KA")


# ----------------------------------------------------------------------------------------------- conversations
def test_title_is_the_first_question_trimmed():
    assert av.conversation_title("Which aircraft lands next?") == "Which aircraft lands next?"
    t = av.conversation_title("x" * 100)
    assert len(t) <= 48 and t.endswith("…")
    assert av.conversation_title("  ") == "New conversation" and av.conversation_title(None) == "New conversation"


def test_starting_a_new_conversation_archives_the_current_one_and_ignores_an_empty_one():
    past, cur = av.start_new([], [entry()])
    assert cur == [] and len(past) == 1 and past[0]["title"] == "Which aircraft lands next?" and len(past[0]["chat"]) == 1
    past2, cur2 = av.start_new(past, [])
    assert past2 == past and cur2 == []                                    # nothing to archive


def test_opening_a_past_conversation_swaps_it_with_the_current_one_without_losing_either():
    past, cur = av.start_new([], [entry(turn(q="first"))])
    past, cur = av.start_new(past, [entry(turn(q="second"))])           # past = [first, second]
    assert [p["title"] for p in past] == ["second", "first"]
    past, cur = av.open_past(past, [entry(turn(q="third"))], 1)
    assert [e["turn"].question for e in cur] == ["first"]
    assert sorted(p["title"] for p in past) == ["second", "third"]


def test_opening_with_a_bad_index_changes_nothing_and_the_archive_is_capped():
    past, cur = av.start_new([], [entry()])
    assert av.open_past(past, cur, 5) == (past, cur) and av.open_past(past, cur, -1) == (past, cur)
    p = []
    for i in range(30):
        p, _ = av.start_new(p, [entry(turn(q=f"q{i}"))])
    assert len(p) == 12 and p[0]["title"] == "q29"                         # newest first, oldest dropped
