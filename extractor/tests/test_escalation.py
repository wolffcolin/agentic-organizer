"""Mode `auto`: rules, then the local model, then Claude only when the local result can't be trusted."""
from datetime import date

from extractor import router
from extractor.llm import ClaudeError
from extractor.readers import load_doc

NOTES = "CSCI 498 notes\nHW 1 due Sep 4\nThe guest speaker comes Oct 9 and slides are needed\n"
GOOD = ('{"items":[{"type":"todo","text":"Bring slides","date":"2026-10-09",'
        '"quote":"The guest speaker comes Oct 9","changed":false}]}')
INVENTED = '{"items":[{"type":"exam","text":"Midterm","date":"2026-10-20","quote":"Midterm Oct 20"}]}'
EMPTY = '{"items":[]}'


def doc(tmp_path, text=NOTES):
    f = tmp_path / "CSCI 498 notes.txt"
    f.write_text(text)
    return load_doc(f, tmp_path, ref_date=date(2026, 9, 1))


class Calls:
    """Fake local + Claude that record who was asked."""
    def __init__(self, local, claude=GOOD):
        self.log, self._l, self._c = [], local, claude

    def _answer(self, tier, v):
        self.log.append(tier)
        if isinstance(v, Exception):
            raise v
        return v

    def local(self, p):
        return self._answer("local", self._l)

    def claude(self, p):
        return self._answer("claude", self._c)


def run(d, c):
    return router.run([d], "auto", call=c.local, claude_call=c.claude)


def test_good_local_answer_never_reaches_claude(tmp_path):
    c = Calls(GOOD)
    items, report = run(doc(tmp_path), c)
    assert c.log == ["local"] and "escalated" not in report and "claude_calls" not in report
    assert {i.text: i.origin for i in items} == {"HW 1": "rules", "Bring slides": "local"}


def test_local_failure_escalates_to_claude(tmp_path):
    c = Calls(ClaudeError("server down"))
    items, report = run(doc(tmp_path), c)
    assert c.log == ["local", "claude"]
    assert report["escalated"] == [{"file": "CSCI 498 notes.txt", "reason": "local model failed (server down)"}]
    assert {i.text: i.origin for i in items} == {"HW 1": "rules", "Bring slides": "claude"}


def test_invented_local_item_escalates_and_is_replaced(tmp_path):
    c = Calls(INVENTED)
    items, report = run(doc(tmp_path), c)
    assert c.log == ["local", "claude"] and "failed the ground check" in report["escalated"][0]["reason"]
    assert {i.text for i in items} == {"HW 1", "Bring slides"}          # Claude's answer, not the invented midterm
    assert report["dropped_ungrounded"] == []


def test_nothing_found_in_a_file_full_of_dates_escalates(tmp_path):
    text = "CSCI 498 notes\nplan: Sep 8 then Sep 15 then Sep 22 then Sep 29 for the lab sessions\n"
    c = Calls(EMPTY, claude=EMPTY)
    _, report = run(doc(tmp_path, text), c)
    assert c.log == ["local", "claude"] and "nothing found" in report["escalated"][0]["reason"]


def test_local_saying_nothing_in_a_dateless_file_is_trusted(tmp_path):
    c = Calls(EMPTY)
    _, report = run(doc(tmp_path, "CSCI 498 notes\nthe guest speaker is coming so prepare\n"), c)
    assert "claude" not in c.log and "escalated" not in report


def test_claude_also_failing_keeps_rules_and_says_so(tmp_path):
    c = Calls(INVENTED, claude=ClaudeError("offline"))
    items, report = run(doc(tmp_path), c)
    assert [i.text for i in items] == ["HW 1"]
    assert any("escalation to Claude failed" in w for w in report["warnings"])


def test_everything_down_still_returns_rules(tmp_path):
    c = Calls(ClaudeError("a"), claude=ClaudeError("b"))
    items, report = run(doc(tmp_path), c)
    assert [i.text for i in items] == ["HW 1"] and report["warnings"]


GRID = ("Tuesday Detailed Course Schedule - Spring 2023\nWeek Monday Tuesday Wednesday Thursday Friday\n"
        "2 January 16 January 17 January 18 January 19 January 20\nPackback - Introductory\nDiscussion Closes\n")


def test_grid_in_auto_goes_straight_to_claude_whole(tmp_path):
    f = tmp_path / "grid.txt"
    f.write_text(GRID)
    d = load_doc(f, tmp_path, ref_date=date(2023, 1, 9))
    reply = ('{"items":[{"type":"deadline","text":"Packback Introductory Discussion","date":"2023-01-20",'
             '"quote":"Packback - Introductory\\nDiscussion Closes"}]}')
    c = Calls(EMPTY, claude=reply)
    items, report = run(d, c)
    assert c.log == ["claude"]                                           # no local attempt on a grid
    assert report["escalated"] == [{"file": "grid.txt", "reason": "calendar grid"}]
    assert [(i.text, i.date) for i in items] == [("Packback Introductory Discussion", date(2023, 1, 20))]


def test_auto_defaults_use_local_then_claude(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(router, "call_local", lambda p: seen.append("local") or INVENTED)
    monkeypatch.setattr(router, "call_claude", lambda p: seen.append("claude") or GOOD)
    router.run([doc(tmp_path)], "auto")
    assert seen == ["local", "claude"]


def test_other_modes_never_escalate(tmp_path):
    c = Calls(INVENTED)
    for mode in ("hybrid-local",):
        _, report = router.run([doc(tmp_path)], mode, call=c.local, claude_call=c.claude)
        assert "claude" not in c.log and "escalated" not in report


# ---------- calendar-grid PDFs: Claude reads the page itself ----------
def _pdf_grid_doc(tmp_path):
    from extractor.models import Doc
    pdf = tmp_path / "Schedule - Spring 2023.pdf"
    pdf.write_bytes(b"%PDF-fake")
    return Doc(path=pdf.name, abs_path=str(pdf), text=GRID, doc_date=date(2023, 1, 9), ref_date=date(2023, 1, 9))


VISUAL = ('{"items":[{"type":"deadline","text":"Packback Introductory Discussion Closes","date":"2023-01-20",'
          '"quote":"Packback - Introductory Discussion Closes"}]}')


def test_grid_pdf_is_sent_as_a_file_not_as_scrambled_text(tmp_path):
    d = _pdf_grid_doc(tmp_path)
    seen = []

    def claude(prompt, files=None):
        seen.append((prompt, files))
        return VISUAL

    items, report = router.run([d], "hybrid", call=claude)
    ((prompt, files),) = seen
    assert list(files) == ["grid.pdf"] and files["grid.pdf"] == d.abs_path
    assert "grid.pdf" in prompt and "2023" in prompt and "not from any weekday in the title" in prompt
    assert [(i.text, i.date) for i in items] == [("Packback Introductory Discussion Closes", date(2023, 1, 20))]


def test_grid_pdf_falls_back_to_text_windows_if_the_file_read_fails(tmp_path):
    d = _pdf_grid_doc(tmp_path)
    calls = []

    def claude(prompt, files=None):
        calls.append(files)
        if files:
            raise ClaudeError("Read tool unavailable")
        return VISUAL

    items, _ = router.run([d], "hybrid", call=claude)
    assert [bool(f) for f in calls] == [True, False] and len(items) == 1


def test_local_modes_never_send_the_pdf(tmp_path):
    d = _pdf_grid_doc(tmp_path)
    for mode in ("rules", "local", "hybrid-local"):
        calls = []
        router.run([d], mode, call=lambda p, files=None: calls.append(files) or '{"items":[]}')
        assert calls == [], mode
