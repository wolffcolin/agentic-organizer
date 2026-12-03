"""Classifier + proposer on the proposal's five examples, plus the safety rules of a dry run."""
import hashlib
import json

import pytest
from conftest import EXPECTED, make_docx, make_pdf

from organizer import cli
from organizer.classify import doc_kind, find_codes
from organizer.propose import target_of, topic_from
from organizer.scan import record_id, scan, validate


def by_path(payload):
    return {r["path"]: r for r in payload["records"]}


def folder_hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_five_examples_match_the_users_answers(five_examples):
    recs = by_path(scan(five_examples))
    assert set(recs) == set(EXPECTED)
    for path, (cls, target, ask) in EXPECTED.items():
        r = recs[path]
        assert r["class"] == cls, path
        assert target_of(r) == target, path
        assert r["needs_user"] is ask, path
    assert "Which class" in recs["img1099.png"]["question"]


def test_output_follows_the_shared_schema_and_extractor_ids(five_examples):
    payload = scan(five_examples)
    assert validate(payload) == []
    for r in payload["records"]:
        assert r["id"] == record_id(r["path"])
        assert r["items"] == []


def test_scan_changes_nothing(five_examples):
    before = folder_hashes(five_examples)
    scan(five_examples)
    assert folder_hashes(five_examples) == before


def test_stops_reading_once_sure(five_examples):
    rep = scan(five_examples)["_organizer"]
    assert rep["pages_read"] < rep["pages_total"]


def test_prerequisite_does_not_steal_the_class(tmp_path):
    make_pdf(tmp_path / "outline.pdf", ["MATH 332 Linear Algebra\nPrerequisite: MATH 213 and CSCI 101\nWeek 1"])
    r = scan(tmp_path)["records"][0]
    assert r["class"] == "MATH332" and not r["needs_user"]


def test_two_classes_with_equal_evidence_ask_the_user(tmp_path):
    make_pdf(tmp_path / "doc.pdf", ["Shared project notes", "", "", "", "", "",
                                    "Used in CSCI 498 and in DSCI 475"])
    r = scan(tmp_path)["records"][0]
    assert r["needs_user"] and r["question"]


def test_class_map_alias(tmp_path):
    make_docx(tmp_path / "week3.docx", "Week 3 notes", ["Coding with AI Agents: context windows"])
    r = scan(tmp_path, class_map={"Coding with AI Agents": "CSCI498"})["records"][0]
    assert r["class"] == "CSCI498"


def test_unreadable_pdf_asks(tmp_path):
    (tmp_path / "scan_0004.pdf").write_bytes(b"garbage")
    r = scan(tmp_path)["records"][0]
    assert r["needs_user"] and "couldn't read" in r["question"]
    assert r["proposed_name"] is None and r["proposed_folder"] is None


def test_collisions_get_numbered(tmp_path):
    make_pdf(tmp_path / "a" / "CSCI498 syllabus.pdf", ["CSCI 498 Syllabus"])
    make_pdf(tmp_path / "b" / "CSCI498 syllabus.pdf", ["CSCI 498 Syllabus"])
    targets = sorted(target_of(r) for r in scan(tmp_path)["records"])
    assert targets == ["CSCI498/CSCI498_Syllabus.pdf", "CSCI498/CSCI498_Syllabus_2.pdf"]


def test_existing_file_is_not_overwritten(tmp_path):
    make_pdf(tmp_path / "CSCI498" / "CSCI498_Syllabus.pdf", ["CSCI 498 Syllabus"])
    make_pdf(tmp_path / "Downloads" / "syllabus.pdf", ["CSCI 498 Syllabus v2"])
    recs = by_path(scan(tmp_path))
    assert target_of(recs["CSCI498/CSCI498_Syllabus.pdf"]) is None
    assert target_of(recs["Downloads/syllabus.pdf"]) == "CSCI498/CSCI498_Syllabus_2.pdf"


@pytest.mark.parametrize("s, codes", [
    ("CSCI575_Lec07", ["CSCI575"]), ("csci 498 notes", ["CSCI498"]), ("img1099", []),
    ("Room 340, Page 101", []), ("Fall 2026", []), ("HW 123", []),
])
def test_find_codes(s, codes):
    assert find_codes(s, strict_case=False) == codes


def test_doc_kind_and_topic():
    k = doc_kind("CSCI575_Lec07_eigen", "")
    assert (k.doc_type, k.number) == ("lecture", 7)
    k = doc_kind("Notes Chapter 7 Study Guide", "")
    assert (k.doc_type, k.chapter) == ("study_guide", 7)
    assert topic_from("Lecture 7: Eigenvalues and Eigenvectors", "lecture") == "Eigenvalues_Eigenvectors"
    assert topic_from("DSCI475 announcement - HW4 extension", "announcement") == "HW4_Extension"
    assert topic_from("announcement_nov8", "announcement") is None  # no repeated "Announcement", no date
    assert topic_from("lecture_07_linear_maps", "lecture") == "Linear_Maps"


def test_extractor_fixture_folder():
    """The team update's two checks, on Colin's fixture folder (extractor/tests/fixtures/semester)."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "extractor" / "tests" / "fixtures" / "semester"
    if not root.is_dir():
        pytest.skip("extractor fixtures not on this branch")
    targets = {r["path"]: target_of(r) for r in scan(root)["records"]}
    # a syllabus already in its class folder is renamed in place (proposed_folder null = no move)
    assert targets["CSCI498/syllabus.txt"] == "CSCI498/CSCI498_Syllabus.txt"
    assert targets["DSCI475/syllabus.txt"] == "DSCI475/DSCI475_Syllabus.txt"
    assert targets["DSCI475/announcement_nov8.txt"] == "DSCI475/Announcements/DSCI475_Announcement.txt"


# ---- hybrid mode, with a fake Claude so tests never call the real one --------------------

def fake(reply):
    calls = []

    def runner(prompt):
        calls.append(prompt)
        return reply
    return runner, calls


def test_hybrid_only_asks_claude_about_unsure_files(five_examples):
    runner, calls = fake('{"class": null, "confidence": 0.1, "reason": "no evidence"}')
    scan(five_examples, mode="hybrid", runner=runner)
    assert len(calls) == 0  # every readable example is already confident; the image has no text to send


def test_hybrid_accepts_a_grounded_answer(tmp_path):
    (tmp_path / "CSCI498").mkdir()
    make_docx(tmp_path / "CSCI498" / "x.docx", None, ["placeholder"])
    make_docx(tmp_path / "meeting.docx", "Sprint notes", ["We discussed the agent loop and tool calls."])
    runner, calls = fake('Sure: {"class": "CSCI498", "doc_type": "notes", "topic": "Agent Loop", '
                         '"confidence": 0.9, "reason": "agent loop is CSCI 498 material"}')
    r = by_path(scan(tmp_path, mode="hybrid", runner=runner))["meeting.docx"]
    assert len(calls) == 1  # x.docx sits in a CSCI498 folder, so the rules are already sure about it
    assert r["class"] == "CSCI498" and r["confidence"] == 0.85 and not r["needs_user"]
    assert "by Claude" in r["summary"]


def test_hybrid_drops_an_invented_class(tmp_path):
    make_docx(tmp_path / "meeting.docx", "Sprint notes", ["We discussed the agent loop."])
    runner, _ = fake('{"class": "PHYS999", "doc_type": "notes", "confidence": 0.95, "reason": "guess"}')
    payload = scan(tmp_path, mode="hybrid", runner=runner)
    r = payload["records"][0]
    assert r["class"] is None and r["needs_user"]
    assert any("PHYS999" in w for w in payload["_organizer"]["warnings"])


def test_hybrid_survives_claude_failing(tmp_path):
    make_docx(tmp_path / "meeting.docx", "Sprint notes", ["text"])

    def boom(prompt):
        raise RuntimeError("usage limit")
    payload = scan(tmp_path, mode="hybrid", runner=boom)
    assert payload["records"][0]["needs_user"]
    assert any("unavailable" in w for w in payload["_organizer"]["warnings"])


def test_cli_writes_valid_json(five_examples, tmp_path, capsys):
    out = tmp_path / "records.json"
    assert cli.main(["scan", str(five_examples), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert validate(payload) == [] and len(payload["records"]) == 6
    assert "ASK" in capsys.readouterr().err
