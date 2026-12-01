"""Decide which course a file belongs to and what kind of document it is, by rules.

Evidence, strongest first: a course code in a folder name or the file name, then the
document's title, then the first lines of its first page, then the rest of the text.
Each code found earns points; the confidence comes from how many points the winner has
and how far ahead of the runner-up it is. Reading stops as soon as the confidence is
high enough (`ENOUGH`), so most files are classified from page one.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from .readers import OpenedFile

# A course code: 2-4 letters, an optional space/underscore/dash, then exactly 3 digits.
CODE_RE = re.compile(r"(?<![A-Za-z])([A-Za-z]{2,4})[ _-]?(\d{3})(?!\d)")
# Words that look like a course prefix but are not ("Room 340", "Page 101").
NOT_COURSES = {"HW", "LEC", "CH", "CHAP", "PG", "PP", "PAGE", "ROOM", "RM", "EX", "LAB", "QUIZ",
               "TEST", "SEC", "UNIT", "WEEK", "IMG", "DSC", "PXL", "PIC", "FIG", "NO", "PT", "VOL",
               "ED", "APT", "STE", "BOX", "ID", "TOP", "PART", "STEP", "NUM", "VER", "REV"}
# A line naming another course rather than this one.
OTHER_COURSE_LINE = re.compile(r"pre-?req|co-?req|requisite|formerly|cross-?listed|see also|follow-?up", re.I)

ENOUGH = 0.80        # stop reading pages once confidence reaches this
MAX_PAGES = 3        # never read more than this many pages to classify
KNOWN_BOOST = 1.25   # codes that name a folder in the scan (or are in the class map) are likelier


def find_codes(s: str, *, strict_case: bool) -> list[str]:
    """Course codes in s, normalised to e.g. CSCI575. Text requires capitals; names don't."""
    out = []
    for letters, digits in CODE_RE.findall(s):
        if strict_case and not letters.isupper():
            continue
        prefix = letters.upper()
        if prefix not in NOT_COURSES:
            out.append(f"{prefix}{digits}")
    return out


# ---- document type and numbers -------------------------------------------------------

DOC_TYPES = [  # order matters: the first match wins
    ("syllabus", re.compile(r"\bsyllabus\b", re.I)),
    ("announcement", re.compile(r"\bannouncements?\b|\bextension\b", re.I)),
    ("study_guide", re.compile(r"\bstudy ?guide\b|\breview sheet\b", re.I)),
    ("exam", re.compile(r"\b(midterm|final exam|exam|quiz)\b", re.I)),
    ("homework", re.compile(r"\b(hw|homework|assignment|problem set|pset)\b", re.I)),
    ("lecture", re.compile(r"\b(lec|lecture|slides)\b", re.I)),
]
LECTURE_NO = re.compile(r"\b(?:lec|lecture)\s*#?\s*(\d{1,3})\b", re.I)
HW_NO = re.compile(r"\b(?:hw|homework|assignment|problem set|pset)\s*#?\s*(\d{1,3})\b", re.I)
CHAPTER_NO = re.compile(r"\b(?:ch|chap|chapter)\.?\s*(\d{1,3})\b", re.I)
EXAM_KIND = re.compile(r"\b(midterm|final|quiz)\b", re.I)


def words_view(s: str) -> str:
    """'CSCI575_Lec07-notes' -> 'CSCI 575 Lec 07 notes', so word boundaries work on file names."""
    s = re.sub(r"[_\-.()\[\]]+", " ", s)
    s = re.sub(r"(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def head_lines(text: str, n: int) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()][:n]


@dataclass
class DocKind:
    doc_type: str = "notes"
    number: int | None = None      # lecture or homework number
    chapter: int | None = None
    exam_kind: str | None = None   # Midterm / Final / Quiz


def doc_kind(name_and_title: str, first_page: str) -> DocKind:
    """Type from the name and title first; the first few lines of the page only if they say nothing."""
    k = DocKind()
    sources = [words_view(name_and_title), words_view(" ".join(head_lines(first_page, 5)))]
    for src in sources:
        hit = next((t for t, rx in DOC_TYPES if rx.search(src)), None)
        if hit:
            k.doc_type = hit
            break
    for src in sources:
        if k.number is None:
            m = (LECTURE_NO if k.doc_type == "lecture" else HW_NO).search(src)
            if m and k.doc_type in ("lecture", "homework"):
                k.number = int(m.group(1))
        if k.chapter is None and (m := CHAPTER_NO.search(src)):
            k.chapter = int(m.group(1))
        if k.exam_kind is None and k.doc_type == "exam" and (m := EXAM_KIND.search(src)):
            k.exam_kind = m.group(1).capitalize()
    return k


# ---- class -----------------------------------------------------------------------------

@dataclass
class Guess:
    cls: str | None
    confidence: float
    kind: DocKind
    pages_read: int
    reasons: list[str] = field(default_factory=list)
    runner_up: str | None = None
    origin: str = "rules"


def _confidence(scores: dict[str, float]) -> tuple[str | None, float, str | None]:
    if not scores:
        return None, 0.0, None
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    top, s1 = ranked[0]
    second, s2 = ranked[1] if len(ranked) > 1 else (None, 0.0)
    strength = 1 - math.exp(-s1 / 1.2)          # 1 point -> 0.57, 2 -> 0.81, 3 -> 0.92
    share = s1 / (s1 + s2)                      # 1.0 when nothing competes
    return top, round(min(0.98, strength * share), 2), second


def classify(rel_path: str, f: OpenedFile, *, known: set[str] | None = None,
             class_map: dict[str, str] | None = None) -> Guess:
    known = known or set()
    cmap = {k.upper().replace(" ", ""): v for k, v in (class_map or {}).items()}
    aliases = {k: v for k, v in (class_map or {}).items() if not CODE_RE.fullmatch(k.replace(" ", ""))}
    scores: dict[str, float] = defaultdict(float)
    why: dict[str, list[str]] = defaultdict(list)

    def add(code: str, pts: float, reason: str) -> None:
        code = cmap.get(code, code)
        if code in known:
            pts *= KNOWN_BOOST
        scores[code] += pts
        why[code].append(reason)

    p = PurePosixPath(rel_path)
    for folder in p.parts[:-1]:
        for c in set(find_codes(folder, strict_case=False)):
            add(c, 3.0, f"folder '{folder}'")
    for c in set(find_codes(p.stem, strict_case=False)):
        add(c, 3.0, "file name")
    if f.title:
        for c in set(find_codes(f.title, strict_case=False)):
            add(c, 2.5, "title")
    for alias, cls in aliases.items():
        if alias.lower() in f"{rel_path} {f.title or ''}".lower():
            scores[cls] += 2.5
            why[cls].append(f"name matches '{alias}'")

    pages_read = 0
    first_page = ""
    cls, conf, second = _confidence(scores)
    for i in range(min(MAX_PAGES, f.page_count)):
        if conf >= ENOUGH:
            break
        text = f.page(i)
        pages_read = i + 1
        if i == 0:
            first_page = text
        lines = [ln for ln in text.splitlines() if ln.strip()]
        seen: dict[str, int] = defaultdict(int)
        for n, line in enumerate(lines):
            if OTHER_COURSE_LINE.search(line):
                continue  # "Prerequisite: CSCI 261" names a different course on purpose; it is not a vote
            for c in find_codes(line, strict_case=True):
                seen[c] += 1
                if seen[c] > 1:
                    pts = 0.25 if i == 0 and n < 40 else 0.1
                elif i == 0 and n < 5:
                    pts = 2.0
                elif i == 0 and n < 40:
                    pts = 1.0
                else:
                    pts = 0.5
                add(c, pts, f"text, page {i + 1}" if seen[c] == 1 else "repeated in text")
        for alias, cls_ in aliases.items():
            if alias.lower() in text.lower():
                scores[cls_] += 1.0
                why[cls_].append(f"text mentions '{alias}'")
        cls, conf, second = _confidence(scores)

    if not first_page and f.page_count:
        first_page = f.page(0)
        pages_read = max(pages_read, 1)

    kind = doc_kind(f"{p.stem} {f.title or ''}", first_page)
    reasons = list(dict.fromkeys(why.get(cls, []))) if cls else []
    return Guess(cls=cls, confidence=conf, kind=kind, pages_read=pages_read,
                 reasons=reasons, runner_up=second)


def known_classes(rel_paths: list[str], class_map: dict[str, str] | None = None) -> set[str]:
    """Course codes that name a folder or file anywhere in the scan, plus the class map's targets."""
    out = set((class_map or {}).values())
    for rp in rel_paths:
        for part in PurePosixPath(rp).parts:
            out.update(find_codes(part, strict_case=False))
    return out
