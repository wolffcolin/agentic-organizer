"""Scan a folder: read, classify and propose for every file, and emit handoff records.

Read-only: nothing in the folder is created, changed or moved (that is the executor's job,
and only for an approved plan). Output follows shared/handoff.schema.json; `items` stays
empty because deadlines come from the extractor, and record ids use the extractor's formula
so the app can join the two by id.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Callable

from . import llm
from .classify import Guess, classify, known_classes
from .propose import propose, resolve_collisions
from .readers import list_files, open_file

MODES = ("rules", "hybrid")
ASK_BELOW = 0.60     # below this the user is asked before anything moves (proposal: "low confidence ... ask")
CLAUDE_BELOW = 0.80  # hybrid: files under this get a second opinion from Claude
SCHEMA_PATH = Path(__file__).resolve().parents[2] / "shared" / "handoff.schema.json"

TYPE_WORDS = {"syllabus": "syllabus", "lecture": "lecture notes", "homework": "homework",
              "exam": "exam", "study_guide": "study guide", "announcement": "announcement",
              "notes": "notes", "image": "image"}


def record_id(rel_path: str) -> str:
    """Same formula as extractor/extractor/records.py, so both parts' records for a file share an id."""
    return "f" + hashlib.sha1(rel_path.encode()).hexdigest()[:8]


def _question(name: str, g: Guess, kind: str, error: str | None) -> str:
    if g.cls is None:
        if kind == "image":
            return f"'{name}' is an image, so I could only go by its name, which has no course code. Which class is it from?"
        if error:
            return f"I couldn't read '{name}' ({error}). Which class is it from?"
        return f"I found no course code in '{name}', its folder or its text. Which class is it from?"
    alt = f", or maybe {g.runner_up}" if g.runner_up else ""
    basis = "; ".join(g.reasons[:2]) or "weak evidence"
    return f"I think '{name}' is {g.cls} ({basis}{alt}) but I'm not sure. Is that right?"


def scan(root: Path, *, mode: str = "rules", class_map: dict[str, str] | None = None,
         runner: Callable[[str], str] | None = None) -> dict:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    root = Path(root).resolve()
    files = list_files(root)
    rels = [f.relative_to(root).as_posix() for f in files]
    known = known_classes(rels, class_map)
    report = {"mode": mode, "files": len(files), "pages_read": 0, "pages_total": 0,
              "claude_calls": 0, "asked_user": 0, "warnings": []}
    records = []

    for path, rel in zip(files, rels):
        f = open_file(path)
        g = classify(rel, f, known=known, class_map=class_map)
        if f.kind == "image":
            g.kind.doc_type = "image"
        first_page = f.page(0) if f.page_count else ""
        title = f.title

        if mode == "hybrid" and g.confidence < CLAUDE_BELOW and first_page.strip():
            report["claude_calls"] += 1
            op, warn = llm.ask(rel, f.title, first_page, known, set((class_map or {}).values()),
                               **({"runner": runner} if runner else {}))
            if warn:
                report["warnings"].append(warn)
            if op and op.cls and (op.cls == g.cls or op.confidence > g.confidence):
                g.confidence = max(g.confidence, op.confidence) if op.cls == g.cls else op.confidence
                if op.cls != g.cls:
                    g.reasons = [f"Claude: {op.reason}"]
                    g.runner_up = g.cls
                g.cls, g.origin = op.cls, "claude"
                if g.kind.doc_type == "notes" and op.doc_type:
                    g.kind.doc_type = op.doc_type
                title = title or op.topic

        name, folder = propose(rel, g, title, first_page)
        needs_user = g.cls is None or g.confidence < ASK_BELOW
        rec = {
            "id": record_id(rel),
            "path": rel,
            "class": g.cls,
            "proposed_name": name,
            "proposed_folder": folder,
            "confidence": g.confidence,
            "needs_user": needs_user,
            "summary": _summary(g, f.page_count, title, error=f.error),
            "items": [],
        }
        if needs_user:
            rec["question"] = _question(PurePosixPath(rel).name, g, f.kind, f.error)
            report["asked_user"] += 1
        records.append(rec)
        report["pages_read"] += f.pages_read
        report["pages_total"] += f.page_count

    report["warnings"] += resolve_collisions(records, root)
    return {"root": str(root), "scanned_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "records": records, "_organizer": report}


def _summary(g: Guess, page_count: int, title: str | None, error: str | None) -> str:
    what = TYPE_WORDS.get(g.kind.doc_type, "file")
    head = f"{g.cls or 'Unclassified'} {what}"
    if title:
        head += f": {title.strip()[:60]}"
    if error:
        return f"{head} (not read: {error})"
    if page_count:
        head += f" (classified from {g.pages_read} of {page_count} page{'s' if page_count != 1 else ''}"
        head += ", by Claude)" if g.origin == "claude" else ")"
    return head + "."


def validate(payload: dict) -> list[str]:
    from jsonschema import Draft202012Validator
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return [f"{'/'.join(map(str, e.absolute_path))}: {e.message}"
            for e in Draft202012Validator(schema).iter_errors(payload)]
