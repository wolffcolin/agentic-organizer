"""Turn a classification into a proposed file name and folder.

Convention (proposal example 1): <CLASS>_<Kind><NN>_<Topic>.<ext> inside <CLASS>/<Subfolder>,
e.g. CSCI575_Lec07_Eigenvalues.pdf in CSCI575/LectureNotes. A syllabus sits in the class folder itself.
"""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from .classify import CODE_RE, Guess, head_lines

SUBFOLDER = {
    "syllabus": "",
    "lecture": "LectureNotes",
    "homework": "Homework",
    "exam": "Exams",
    "study_guide": "Notes",
    "announcement": "Announcements",
    "notes": "Notes",
    "image": "Images",
}

# File names that say nothing about the content: img1099, Document (3), download, scan_0004.
RANDOM_STEM = re.compile(
    r"^(img|image|dsc|pxl|photo|scan|screenshot|screen shot|document|doc|download|untitled|file|"
    r"new|notes?|copy)?[\s_-]*\(?\d*\)?(\s*\(\d+\))?$", re.I)
HEXISH = re.compile(r"^[0-9a-f-]{8,}$", re.I)

STOP = {"the", "a", "an", "of", "and", "on", "for", "to", "in", "with", "by", "at", "is", "notes",
        "note", "course", "class", "copy", "final", "version", "v"}
SEMESTER = re.compile(r"\b(fall|spring|summer|winter)\b\s*'?\d{0,4}|\b20\d\d\b", re.I)
DATE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(st|nd|rd|th)?\b|"
                  r"\b\d{1,2}[/-]\d{1,2}([/-]\d{2,4})?\b|\bposted\b.*$", re.I)
# Words that the kind label already says, per doc type.
KIND_WORDS = {
    "lecture": r"\b(lec|lecture|slides)\b\s*#?\s*\d*",
    "homework": r"\b(hw|homework|assignment|problem set|pset)\b\s*#?\s*\d*",
    "study_guide": r"\bstudy ?guide\b|\breview sheet\b|\b(ch|chap|chapter)\b\.?\s*\d*",
    "exam": r"\b(midterm|final exam|exam|quiz)\b",
    "announcement": r"\bannouncements?\b",
    "syllabus": r"\bsyllabus\b",
    "notes": r"\b(ch|chap|chapter)\b\.?\s*\d*",
}
BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MAX_NAME = 80


def kind_label(g: Guess) -> str:
    k = g.kind
    if k.doc_type == "lecture":
        return f"Lec{k.number:02d}" if k.number is not None else "Lecture"
    if k.doc_type == "homework":
        return f"HW{k.number:02d}" if k.number is not None else "Homework"
    if k.doc_type == "study_guide":
        return (f"Ch{k.chapter:02d}_" if k.chapter is not None else "") + "StudyGuide"
    if k.doc_type == "exam":
        return k.exam_kind or "Exam"
    if k.doc_type == "notes":
        return (f"Ch{k.chapter:02d}_" if k.chapter is not None else "") + "Notes"
    return {"syllabus": "Syllabus", "announcement": "Announcement", "image": "Image"}.get(k.doc_type, "Notes")


def topic_from(text: str | None, doc_type: str, max_words: int = 3) -> str | None:
    """'Lecture 7: Eigenvalues and Eigenvectors' -> 'Eigenvalues_Eigenvectors'."""
    if not text:
        return None
    # File names use _ and - for spaces; "announcement_nov8" must read as "announcement nov 8"
    # or the word and date rules below (which need word boundaries) miss them.
    s = re.sub(r"[_]+", " ", text)
    s = re.sub(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)(\d{1,2})\b", r"\1 \2", s, flags=re.I)
    s = CODE_RE.sub(" ", s)
    s = SEMESTER.sub(" ", s)
    s = DATE.sub(" ", s)
    if doc_type in KIND_WORDS:
        s = re.sub(KIND_WORDS[doc_type], " ", s, flags=re.I)
    words = []
    for w in re.findall(r"[A-Za-z0-9]+", s):
        if w.lower() in STOP or w.isdigit():
            continue
        if re.fullmatch(r"(hw|ch|lec)\d+", w, re.I):
            w = w.upper()
        words.append(w[:1].upper() + w[1:])
        if len(words) == max_words:
            break
    return "_".join(words) or None


def is_random_stem(stem: str) -> bool:
    s = stem.strip()
    return not s or bool(RANDOM_STEM.fullmatch(s)) or bool(HEXISH.fullmatch(s))


def topic(g: Guess, rel_path: str, title: str | None, first_page: str) -> str | None:
    if g.kind.doc_type == "syllabus":
        return None
    stem = PurePosixPath(rel_path).stem
    first_line = next(iter(head_lines(first_page, 1)), None)
    for cand in (title, None if is_random_stem(stem) else stem, first_line):
        t = topic_from(cand, g.kind.doc_type)
        if t:
            return t
    return None


def safe_name(name: str) -> str:
    stem, dot, ext = name.rpartition(".")
    stem = BAD_CHARS.sub("", stem).strip(" ._")[: MAX_NAME - len(ext) - 1]
    return f"{stem}.{ext}" if dot else stem


def propose(rel_path: str, g: Guess, title: str | None, first_page: str) -> tuple[str | None, str | None]:
    """(proposed_name, proposed_folder); None for either means 'keep as is'. Unknown class: no change."""
    if not g.cls:
        return None, None
    p = PurePosixPath(rel_path)
    ext = p.suffix.lower()
    if g.kind.doc_type == "image":
        name = f"{g.cls}_{p.stem}{ext}"
    else:
        parts = [g.cls, kind_label(g)]
        t = topic(g, rel_path, title, first_page)
        if t:
            parts.append(t)
        name = safe_name("_".join(parts) + ext)
    folder = "/".join(x for x in (g.cls, SUBFOLDER.get(g.kind.doc_type, "Notes")) if x)

    current_folder = str(p.parent) if str(p.parent) != "." else ""
    new_name = None if name == p.name else name
    new_folder = None if folder.lower() == current_folder.lower() else folder
    return new_name, new_folder


def target_of(rec: dict) -> str | None:
    """Where a record's file would end up, relative to root, or None when it stays put."""
    if rec["proposed_name"] is None and rec["proposed_folder"] is None:
        return None
    p = PurePosixPath(rec["path"])
    folder = rec["proposed_folder"] if rec["proposed_folder"] is not None else (
        "" if str(p.parent) == "." else str(p.parent))
    name = rec["proposed_name"] or p.name
    return f"{folder}/{name}" if folder else name


def resolve_collisions(records: list[dict], root: Path) -> list[str]:
    """Two proposals for one target, or a target that already exists: number the later ones _2, _3...
    Comparison ignores case, because Windows and macOS file systems do. Returns warnings."""
    warnings = []
    staying = {r["path"].lower() for r in records if target_of(r) is None}
    moving_from = {r["path"].lower() for r in records if target_of(r) is not None}
    taken: set[str] = set(staying)
    for r in records:
        t = target_of(r)
        if t is None:
            continue
        cand, n = t, 1
        while cand.lower() in taken or (
                (Path(root) / cand).exists() and cand.lower() not in moving_from and cand.lower() != r["path"].lower()):
            n += 1
            stem, dot, ext = PurePosixPath(t).name.rpartition(".")
            folder = str(PurePosixPath(t).parent)
            new = f"{stem}_{n}.{ext}" if dot else f"{PurePosixPath(t).name}_{n}"
            cand = new if folder == "." else f"{folder}/{new}"
        if cand != t:
            r["proposed_name"] = PurePosixPath(cand).name
            warnings.append(f"{r['path']}: {t} was taken, proposing {cand}")
        taken.add(cand.lower())
    return warnings
