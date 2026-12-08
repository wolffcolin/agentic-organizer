"""Executor: approved moves only, undo log first, never overwrite, undo restores the folder (checked by hash)."""
import hashlib
import json
import os

import pytest

from organizer import cli, executor
from organizer.executor import LOG_DIR, apply, undo
from organizer.propose import target_of
from organizer.scan import scan


def fingerprint(root):
    """Every file (path -> SHA-256) and every folder, ignoring the undo-log folder."""
    files, dirs = {}, set()
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if rel == LOG_DIR or rel.startswith(LOG_DIR + "/"):
            continue
        if p.is_file():
            files[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        else:
            dirs.add(rel)
    return files, dirs


def plan_from_scan(root, approve=None):
    """What the app's buildApprovedPlan() sends: checked moves approved, unchecked ones rejected."""
    moves, rejected = [], []
    for r in scan(root)["records"]:
        to = target_of(r)
        if to is None:
            continue
        if approve is None or r["path"] in approve:
            moves.append({"id": r["id"], "from": r["path"], "to": to})
        else:
            rejected.append(r["id"])
    return {"root": str(root), "approved_moves": moves, "rejected_ids": rejected, "approved_item_ids": []}


def test_apply_then_undo_restores_the_folder_exactly(five_examples):
    before = fingerprint(five_examples)
    plan = plan_from_scan(five_examples)
    assert len(plan["approved_moves"]) == 4

    res = apply(plan)
    assert res["ok"] and res["moved"] == 4, res["message"]
    files, _ = fingerprint(five_examples)
    lecture = "CSCI575/LectureNotes/CSCI575_Lec07_Eigenvalues.pdf"
    assert files[lecture] == before[0]["CSCI 575 Course Notes/Lecture7.pdf"]  # moved, contents unchanged
    assert "CSCI 575 Course Notes/Lecture7.pdf" not in files

    res = undo(five_examples)
    assert res["ok"] and res["moved"] == 4, res["message"]
    assert "every hash matches" in res["message"]
    assert fingerprint(five_examples) == before  # same files, same contents, no leftover folders


def test_rejected_moves_leave_files_untouched(five_examples):
    before, _ = fingerprint(five_examples)
    res = apply(plan_from_scan(five_examples, approve={"Notes.docx"}))
    assert res["moved"] == 1
    after, _ = fingerprint(five_examples)
    for path in ("CSCI 575 Course Notes/Lecture7.pdf", "Downloads/syllabus (1).pdf",
                 "Downloads/DSCI475 announcement - HW4 extension.pdf", "img1099.png"):
        assert after[path] == before[path]


def test_log_is_written_with_hashes(five_examples):
    res = apply(plan_from_scan(five_examples))
    log = json.loads(open(res["log"], encoding="utf-8").read())
    assert log["status"] == "applied"
    assert all(len(m["sha256"]) == 64 and m["status"] == "moved" for m in log["moves"])
    assert "CSCI575/LectureNotes" in log["created_dirs"]


@pytest.mark.parametrize("bad, why", [
    ({"from": "../outside.pdf", "to": "x.pdf"}, "inside the folder"),
    ({"from": "Notes.docx", "to": "C:/Windows/evil.docx"}, "inside the folder"),
    ({"from": "Notes.docx", "to": "/etc/evil.docx"}, "inside the folder"),
    ({"from": "missing.pdf", "to": "x.pdf"}, "not a file"),
    ({"from": "Notes.docx", "to": "img1099.png"}, "already exists"),
    ({"from": "Notes.docx", "to": ".organizer/x.docx"}, "undo-log folder"),
])
def test_a_bad_move_rejects_the_whole_plan(five_examples, bad, why):
    before = fingerprint(five_examples)
    plan = plan_from_scan(five_examples)
    plan["approved_moves"].append({"id": "bad", **bad})
    res = apply(plan)
    assert not res["ok"] and res["moved"] == 0
    assert why in res["message"]
    assert fingerprint(five_examples) == before
    assert not (five_examples / LOG_DIR).exists()


def test_two_files_to_one_target_is_rejected(five_examples):
    plan = {"root": str(five_examples), "approved_moves": [
        {"id": "a", "from": "Notes.docx", "to": "X/same.pdf"},
        {"id": "b", "from": "img1099.png", "to": "x/SAME.pdf"}]}
    res = apply(plan)
    assert not res["ok"] and "two files would land" in res["message"]


def test_failure_halfway_rolls_back(five_examples, monkeypatch):
    before = fingerprint(five_examples)
    real_rename, calls = os.rename, []

    def flaky(src, dst):
        calls.append(src)
        if len(calls) == 2:
            raise PermissionError("file is open in another program")
        return real_rename(src, dst)
    monkeypatch.setattr(executor.os, "rename", flaky)

    res = apply(plan_from_scan(five_examples))
    assert not res["ok"] and res["moved"] == 0
    assert "open in another program" in res["message"]
    assert fingerprint(five_examples) == before


def test_undo_reports_a_file_edited_after_the_move(five_examples):
    apply(plan_from_scan(five_examples, approve={"Notes.docx"}))
    moved = five_examples / "CSCI498" / "Notes" / "CSCI498_Ch07_StudyGuide.docx"
    moved.write_bytes(moved.read_bytes() + b"edited")
    res = undo(five_examples)
    assert not res["ok"] and res["moved"] == 1
    assert "contents changed" in res["message"]
    assert (five_examples / "Notes.docx").exists()


def test_undo_never_overwrites_a_new_file(five_examples):
    apply(plan_from_scan(five_examples, approve={"Notes.docx"}))
    (five_examples / "Notes.docx").write_text("a new file the user made")
    res = undo(five_examples)
    assert not res["ok"] and "occupied" in res["message"]
    assert (five_examples / "Notes.docx").read_text() == "a new file the user made"
    assert (five_examples / "CSCI498" / "Notes" / "CSCI498_Ch07_StudyGuide.docx").exists()


def test_undo_twice_and_nothing_to_undo(five_examples):
    assert undo(five_examples)["message"] == "Nothing to undo."
    apply(plan_from_scan(five_examples))
    assert undo(five_examples)["ok"]
    assert undo(five_examples)["message"] == "Nothing to undo."


def test_dry_run_and_empty_plan_change_nothing(five_examples):
    before = fingerprint(five_examples)
    res = apply(plan_from_scan(five_examples), dry_run=True)
    assert res["ok"] and res["moved"] == 0 and len(res["would_move"]) == 4
    assert apply({"root": str(five_examples), "approved_moves": []})["moved"] == 0
    assert fingerprint(five_examples) == before


def test_scan_ignores_the_undo_logs(five_examples):
    apply(plan_from_scan(five_examples))
    assert not any(r["path"].startswith(LOG_DIR) for r in scan(five_examples)["records"])


def test_cli_apply_and_undo_print_the_apps_json(five_examples, tmp_path, capsys):
    before = fingerprint(five_examples)
    plan_file = tmp_path / "approved-plan.json"
    plan_file.write_text(json.dumps(plan_from_scan(five_examples)), encoding="utf-8")

    assert cli.main(["apply", str(plan_file)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True and out["moved"] == 4 and out["message"]

    assert cli.main(["undo", str(five_examples)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True and out["moved"] == 4
    assert fingerprint(five_examples) == before
