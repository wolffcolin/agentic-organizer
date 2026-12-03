"""Local-model modes of the extractor, with the model mocked. Real-model numbers: `python -m extractor.bench`."""
from datetime import date

from extractor import router
from extractor.llm import ClaudeError, to_items
from extractor.readers import load_doc

NOTES = "CSCI 498 notes\nHW 1 due Sep 4\nThe guest speaker comes Oct 9 and slides are needed\n"
REPLY = ('{"items":[{"type":"todo","text":"Bring slides","date":"2026-10-09",'
         '"quote":"The guest speaker comes Oct 9","changed":false}]}')


def _doc(tmp_path, text=NOTES):
    f = tmp_path / "CSCI 498 notes.txt"
    f.write_text(text)
    return load_doc(f, tmp_path, ref_date=date(2026, 9, 1))


def test_hybrid_local_sends_leftovers_to_local_tier_and_tags_origin(tmp_path):
    d = _doc(tmp_path)
    prompts = []
    items, report = router.run([d], "hybrid-local", call=lambda p: prompts.append(p) or REPLY)
    assert len(prompts) == 1 and "guest speaker" in prompts[0]
    assert {i.text: i.origin for i in items} == {"HW 1": "rules", "Bring slides": "local"}
    assert report["local_calls"] == [d.path] and "claude_calls" not in report


def test_default_call_of_local_modes_is_the_local_model(tmp_path, monkeypatch):
    d = _doc(tmp_path)
    seen = []
    monkeypatch.setattr(router, "call_local", lambda p: seen.append("local") or REPLY)
    monkeypatch.setattr(router, "call_claude", lambda p: seen.append("claude") or REPLY)
    router.run([d], "hybrid-local")
    router.run([d], "hybrid")
    assert seen == ["local", "claude"]


def test_local_model_down_falls_back_to_rules_in_hybrid_local(tmp_path):
    d = _doc(tmp_path)

    def down(p):
        raise ClaudeError("local model server unavailable")

    items, report = router.run([d], "hybrid-local", call=down)
    assert [i.text for i in items] == ["HW 1"]
    assert any("Local model unavailable" in w for w in report["warnings"])


def test_local_mode_raises_when_model_down(tmp_path):
    d = _doc(tmp_path)

    def down(p):
        raise ClaudeError("down")

    try:
        router.run([d], "local", call=down)
    except ClaudeError:
        return
    raise AssertionError("local-only mode should raise, there is nothing to fall back to")


def test_invented_local_item_is_dropped_by_ground_check(tmp_path):
    d = _doc(tmp_path, "CSCI 498 notes\nNothing is scheduled yet, maybe Oct 9?\n")
    bad = '{"items":[{"type":"exam","text":"Midterm","date":"2026-10-20","quote":"Midterm Oct 20"}]}'
    items, report = router.run([d], "local", call=lambda p: bad)
    assert items == [] and len(report["dropped_ungrounded"]) == 1


def test_wrong_year_from_model_is_corrected_from_its_own_quote(tmp_path):
    d = _doc(tmp_path)
    raw = [{"type": "deadline", "text": "HW 1", "date": "2024-09-04", "quote": "HW 1 due Sep 4"}]
    (it,) = to_items(raw, d, origin="local")
    assert it.date == date(2026, 9, 4) and it.origin == "local"


def test_model_date_not_in_its_quote_is_left_for_the_ground_check(tmp_path):
    d = _doc(tmp_path)
    raw = [{"type": "deadline", "text": "HW 1", "date": "2026-12-25", "quote": "HW 1 due Sep 4"}]
    (it,) = to_items(raw, d, origin="local")
    assert it.date == date(2026, 12, 25)      # untouched; is_grounded rejects it
