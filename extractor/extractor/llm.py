"""Model calls for the extractor: local (Ollama) or Claude (`claude -p`), both through shared/orgllm.
Only retrieved chunks are sent."""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import date
from pathlib import Path

_SHARED = Path(os.environ.get("ORGANIZER_SHARED") or Path(__file__).resolve().parents[2] / "shared")
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))
import orgllm  # noqa: E402  (shared/orgllm: one client for every part)

from .dates import find_dates
from .models import Chunk, Doc, Item
from .rules import ANCHOR_RE

PROMPT = """You extract deadlines, exams and to-dos from a student's school file.

File: {path}
Course: {cls}
File date (use to resolve relative dates like "next Friday" and missing years): {doc_date}

Rules:
- Only report items that are explicitly in the excerpts below. Never invent dates.
- type is one of: deadline (assignment/project due), exam (exam/midterm/final/quiz), todo (a task for the student).
- date is YYYY-MM-DD, or null for a to-do with no date. time is HH:MM (24h) or null.
- "quote" must be an exact, verbatim substring of the excerpts containing the date (or the to-do).
- If a line says a date was moved/extended/changed, report the NEW date and set "changed": true.
- For an undated to-do tied to an exam ("study ch. 7 before the midterm"), set "anchor" to midterm, final or exam.
- Skip lecture topics, office hours and anything that is not something the student must do or attend.

Reply with ONLY JSON: {{"items":[{{"type":"","text":"","date":null,"time":null,"quote":"","changed":false,"anchor":null}}]}}

{grid_note}Excerpts (line numbers shown for reference only):
{excerpts}
"""

GRID_NOTE = """These excerpts are a weekly calendar grid flattened to text. Each week starts with a row of dates
(Monday to Friday, in order); the cell text that follows belongs to those days in column order, but empty cells
are missing, so decide the day from the wording (a discussion "Closes", a project "Submission", a quiz) and the
neighbouring entries. Only report things the student must submit, take or attend with a stated date; skip reading
assignments, "Class meets", and holidays. If you cannot tell which day a cell belongs to, skip it.

"""


GRID_PDF_PROMPT = """Read the file {name}: a weekly course calendar. Each week is a row and the columns are Monday to
Friday. List what the student must submit, take or attend on a specific date: discussion closings, project
submissions, quizzes, exams. Skip readings, "Class meets", activities and holidays. Decide the day from the column a
cell is printed in, not from any weekday in the title. The semester is in {year}. Use only what is printed.

Reply with ONLY JSON: {{"items":[{{"type":"deadline","text":"","date":"YYYY-MM-DD","quote":""}}]}}
type is deadline, or exam for quizzes and exams; quote is the cell text exactly as printed."""

ClaudeError = orgllm.LLMError   # any model failure (local or Claude); the router falls back to rules on it


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def build_prompt(doc: Doc, chunks: list[Chunk], grid: bool = False) -> str:
    ex = "\n---\n".join(
        "\n".join(f"{c.start + j + 1}: {ln}" for j, ln in enumerate(c.text.splitlines())) for c in chunks)
    return PROMPT.format(path=doc.path, cls=doc.cls or "unknown", doc_date=doc.doc_date.isoformat(), excerpts=ex,
                         grid_note=GRID_NOTE if grid else "")


def call_claude(prompt: str, model: str | None = None, timeout: int = 120, retries: int = 1,
                files: dict | None = None) -> str:
    last = None
    for _ in range(retries + 1):
        try:
            return orgllm.complete(prompt, "claude", model=model, timeout=timeout, files=files)
        except orgllm.LLMError as e:
            last = e
    raise last


def call_local(prompt: str, model: str | None = None, timeout: float | None = None) -> str:
    """Local model, JSON mode, no retries (a second try at temperature 0 gives the same answer)."""
    return orgllm.complete(prompt, "local", json=True, model=model, timeout=timeout)


def parse_items(raw: str) -> list[dict]:
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise ClaudeError("no JSON in Claude reply")
    data = json.loads(m.group(0))
    return [x for x in data.get("items", []) if isinstance(x, dict)]


def _year_from_quote(d: date, quote: str, doc: Doc) -> date:
    """Models guess the year from memory ("2024") and ignore the file date. If the quote holds the same
    month/day, take that date from our parser instead, which knows the semester and file date."""
    if not quote:
        return d
    for h in find_dates(quote, doc.ref_date, doc.doc_date):
        if (h.date.month, h.date.day) == (d.month, d.day):
            return h.date
    return d


def to_items(raw_items: list[dict], doc: Doc, origin: str = "claude") -> list[Item]:
    out: list[Item] = []
    for x in raw_items:
        typ = x.get("type")
        text = (x.get("text") or "").strip()
        if typ not in ("deadline", "exam", "todo") or not text:
            continue
        d = None
        if x.get("date"):
            try:
                d = date.fromisoformat(x["date"])
            except ValueError:
                continue
            d = _year_from_quote(d, (x.get("quote") or "").strip(), doc)
        t = x.get("time")
        if t and not re.fullmatch(r"\d{2}:\d{2}", t):
            t = None
        anchor = x.get("anchor")
        quote = (x.get("quote") or "").strip()
        if anchor not in ("midterm", "final", "exam"):
            m = ANCHOR_RE.search(quote)
            anchor = m.group("a").lower() if m else None
        out.append(Item(typ, text, d, doc.path, quote=quote, time=t, confidence=0.7, origin=origin,
                        override_hint=bool(x.get("changed")), anchor=anchor, doc_date=doc.doc_date))
    return out


def extract_claude(doc: Doc, chunks: list[Chunk], call=call_claude, origin: str = "claude",
                   grid: bool = False) -> list[Item]:
    if not chunks:
        return []
    raw = call(build_prompt(doc, chunks, grid))
    return to_items(parse_items(raw), doc, origin)


def extract_grid_pdf(doc: Doc, call=call_claude) -> list[Item]:
    """Claude reads the PDF itself, so the column of each cell is known. Only called for calendar-grid PDFs."""
    name = "grid.pdf"
    raw = call(GRID_PDF_PROMPT.format(name=name, year=doc.ref_date.year), files={name: doc.abs_path})
    return to_items(parse_items(raw), doc, "claude")


def quote_in_doc(quote: str, doc: Doc) -> bool:
    return bool(quote) and _norm(quote) in _norm(doc.text)


__all__ = ["extract_claude", "extract_grid_pdf", "call_claude", "call_local", "build_prompt", "parse_items", "to_items", "quote_in_doc",
           "ClaudeError", "find_dates"]
