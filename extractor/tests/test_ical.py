"""Canvas .ics ingestion. Synthetic feed; the real one lives in private/."""
from datetime import date

from extractor import ical, records, router
from extractor.readers import iter_files, load_doc, load_docs

ICS = "\r\n".join([
    "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:icalendar-ruby",
    # all-day, course with section letter
    "BEGIN:VEVENT", "UID:event-assignment-1", "DTSTAMP:20261105T100000Z",
    "DTSTART;VALUE=DATE:20261112", "SUMMARY:HW 4 [Fall 2026.DSCI475A.11111]",
    "URL:https://canvas.example/a/1", "END:VEVENT",
    # timed: 23:59 Denver on Nov 30 is 06:59Z on Dec 1 -> must stay Nov 30
    "BEGIN:VEVENT", "UID:event-assignment-2", "DTSTAMP:20261105T100000Z", "DTSTART:20261201T065900Z",
    "SUMMARY:Project 4: Proposal [Fall 2026.CSCI583A.22222]", "END:VEVENT",
    # folded line + escaped comma; three items sharing the prefix "Project 4"
    "BEGIN:VEVENT", "UID:event-assignment-3", "DTSTAMP:20261105T100000Z", "DTSTART;VALUE=DATE:20261208",
    "SUMMARY:Project 4: Demo video\\, with sound [Fall 2026.CSCI5", " 83A.22222]", "END:VEVENT",
    "BEGIN:VEVENT", "UID:event-assignment-4", "DTSTAMP:20261105T100000Z", "DTSTART;VALUE=DATE:20261208",
    "SUMMARY:Project 4: Presentation [Fall 2026.CSCI583A.22222]", "END:VEVENT",
    "BEGIN:VEVENT", "UID:event-assignment-5", "DTSTAMP:20261105T100000Z", "DTSTART;VALUE=DATE:20261103",
    "SUMMARY:L15 Quiz [Fall 2026.CSCI561A.33333]", "END:VEVENT",
    "BEGIN:VEVENT", "UID:event-assignment-6", "DTSTAMP:20261105T100000Z", "DTSTART;VALUE=DATE:20261110",
    "SUMMARY:L16 Quiz [Fall 2026.CSCI561A.33333]", "END:VEVENT",
    # calendar note, and a cross-listed course with only numeric ids
    "BEGIN:VEVENT", "UID:event-calendar-event-7", "DTSTAMP:20261105T100000Z", "DTSTART;VALUE=DATE:20261126",
    "SUMMARY:Campus closed. Thanksgiving holiday. [Fall 2026.CSCI583A.22222]", "END:VEVENT",
    "BEGIN:VEVENT", "UID:event-assignment-8", "DTSTAMP:20261105T100000Z", "DTSTART;VALUE=DATE:20261209",
    "SUMMARY:Project 3: tutor [82648.202680\\, 82649.202680]", "END:VEVENT",
    "END:VCALENDAR", ""])


def _feed(tmp_path, text=ICS):
    f = tmp_path / "canvas.ics"
    f.write_text(text, encoding="utf-8")
    return f


def _run(tmp_path, extra_files=(), **kw):
    f = _feed(tmp_path)
    docs = [d for p, root in iter_files([tmp_path]) for d in load_docs(p, root, **kw)]
    items, report = router.run(docs, "rules")
    return docs, items, report


def test_parse_unfolds_unescapes_and_converts_utc_to_local_day():
    evs = {e.uid: e for e in ical.parse_events(ICS)}
    assert evs["event-assignment-3"].title == "Project 4: Demo video, with sound"      # folded + escaped comma
    assert evs["event-assignment-1"].day == date(2026, 11, 12) and evs["event-assignment-1"].time is None
    e2 = evs["event-assignment-2"]
    assert (e2.day, e2.time) == (date(2026, 11, 30), "23:59")                          # not Dec 1
    assert ical.parse_events(ICS, "UTC")[1].day == date(2026, 12, 1)                   # zone is configurable


def test_course_comes_from_tag_without_section_letter_numeric_ids_need_a_map():
    assert ical.course_of("Fall 2026.DSCI475A.11111") == "DSCI475"
    assert ical.course_of("Fall 2026.CSCI598BA.82357") == "CSCI598"
    assert ical.course_of("82648.202680, 82649.202680") is None
    assert ical.course_of("82648.202680, 82649.202680", {"82648": "CSCI583"}) == "CSCI583"
    assert ical.course_of("Fall 2026.CSCI561A.1", {"CSCI561A": "CSCI561X"}) == "CSCI561X"


def test_one_doc_per_course_and_all_real_events_survive(tmp_path):
    docs, items, report = _run(tmp_path)
    assert sorted(d.path.split("#")[1] for d in docs) == ["CSCI561", "CSCI583", "DSCI475", "unassigned"]
    assert len(items) == 7                                   # 8 events minus the holiday note
    texts = {i.text for i in items}
    assert {"L15 Quiz", "L16 Quiz", "Project 4: Proposal", "Project 4: Presentation",
            "Project 4: Demo video, with sound"} <= texts   # titles intact, nothing merged away
    assert not any("Thanksgiving" in t for t in texts)
    assert any("skipped 1 calendar notes" in w for w in report["warnings"])
    assert any("no course code" in w and "82648" in w for w in report["warnings"])


def test_class_map_files_numeric_courses(tmp_path):
    docs, items, _ = _run(tmp_path, class_map={"82648": "CSCI583"})
    assert "unassigned" not in {d.path.split("#")[1] for d in docs}
    assert next(i for i in items if i.text == "Project 3: tutor").source.endswith("#CSCI583")


def test_canvas_moved_date_beats_older_syllabus_and_cites_both(tmp_path):
    syl = tmp_path / "DSCI 475 syllabus.txt"
    syl.write_text("DSCI 475 syllabus\nHW 4 due Nov 10\n")
    docs, items, _ = _run(tmp_path)
    syl_doc = load_doc(syl, tmp_path, ref_date=date(2026, 9, 1))
    docs = [d for d in docs if d.path.endswith("#DSCI475")] + [syl_doc]
    items, report = router.run(docs, "rules")
    (hw4,) = [i for i in items if i.text == "HW 4"]
    assert hw4.date == date(2026, 11, 12) and len(hw4.sources) == 2
    assert "Nov 10" in hw4.note and "newer" in hw4.note


def test_same_assignment_in_syllabus_and_canvas_appears_once(tmp_path):
    syl = tmp_path / "DSCI 475 syllabus.txt"
    syl.write_text("DSCI 475 syllabus\nHomework 4 due Nov 12\n")
    docs = ical.load_ics_docs(_feed(tmp_path), tmp_path)
    docs = [d for d in docs if d.path.endswith("#DSCI475")] + [load_doc(syl, tmp_path, ref_date=date(2026, 9, 1))]
    items, _ = router.run(docs, "rules")
    assert [i.date for i in items if i.text in ("HW 4", "Homework 4")] == [date(2026, 11, 12)]


def test_records_validate_and_carry_class_and_times(tmp_path):
    docs, items, report = _run(tmp_path)
    payload = records.build(docs, items, str(tmp_path), report)
    assert records.validate(payload) == []
    rec = next(r for r in payload["records"] if r["path"].endswith("#CSCI583"))
    assert rec["class"] == "CSCI583"
    assert any(i["text"] == "Project 4: Proposal" and i["time"] == "23:59" and i["date"] == "2026-11-30"
               for i in rec["items"])


def test_ics_is_discovered_in_folders(tmp_path):
    _feed(tmp_path)
    assert [p.name for p, _ in iter_files([tmp_path])] == ["canvas.ics"]
