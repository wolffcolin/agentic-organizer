"""Second opinion from Claude (`claude -p`) for files the rules are unsure about.

Only used in hybrid mode, and only for low-confidence files with readable text. What is sent:
the file's relative path, its title, the classes already known in the folder, and at most
EXCERPT_CHARS characters of its first page. Nothing else leaves the machine.

Ground check: Claude's answer is accepted only if its class is already known in the folder,
is in the class map, or appears in the file's own path, title or text. An invented class is
dropped and the file goes to the user instead.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable

from .classify import find_codes

EXCERPT_CHARS = 2500
TIMEOUT_S = 120
MAX_CONFIDENCE = 0.85  # a model's word alone never beats strong rule evidence
DOC_TYPES = ["syllabus", "lecture", "homework", "exam", "study_guide", "announcement", "notes"]

PROMPT = """You help sort a student's school files into one folder per course.
Decide which course this file belongs to, using only the evidence below.

Courses already in this folder: {known}
File path: {path}
Title: {title}
Start of the first page:
<<<
{excerpt}
>>>

Reply with one JSON object and nothing else:
{{"class": "<course code such as CSCI575, or null if the evidence does not say>",
 "doc_type": "<one of {types}>",
 "topic": "<2 to 4 words naming the subject, or null>",
 "confidence": <0.0 to 1.0>,
 "reason": "<one short sentence citing the evidence>"}}
If you cannot tell, answer "class": null. Do not guess a course that is not supported by the evidence."""


@dataclass
class Opinion:
    cls: str | None
    doc_type: str | None
    topic: str | None
    confidence: float
    reason: str


Runner = Callable[[str], str]


def run_claude(prompt: str) -> str:
    exe = shutil.which("claude")  # finds claude.cmd on Windows, which subprocess alone would not
    if not exe:
        raise RuntimeError("claude CLI not found on PATH")
    out = subprocess.run([exe, "-p"], input=prompt, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=TIMEOUT_S)
    if out.returncode != 0:
        raise RuntimeError(f"claude -p exited {out.returncode}: {out.stderr.strip()[-300:]}")
    return out.stdout


def ask(path: str, title: str | None, first_page: str, known: set[str], allowed_extra: set[str],
        runner: Runner = run_claude) -> tuple[Opinion | None, str | None]:
    """(opinion, warning). The opinion is None when Claude failed or its class didn't pass the ground check."""
    prompt = PROMPT.format(known=", ".join(sorted(known)) or "(none yet)", path=path, title=title or "(none)",
                           excerpt=first_page[:EXCERPT_CHARS].strip() or "(no text)", types=", ".join(DOC_TYPES))
    try:
        raw = runner(prompt)
    except Exception as e:
        return None, f"{path}: Claude unavailable ({e}); kept the rules' answer"
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        data = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        return None, f"{path}: Claude's reply was not JSON; kept the rules' answer"

    cls = data.get("class")
    cls = re.sub(r"[\s_-]", "", cls).upper() if isinstance(cls, str) and cls.strip() else None
    evidence = set(find_codes(f"{path} {title or ''}", strict_case=False)) | set(
        find_codes(first_page, strict_case=True))
    if cls and cls not in known | allowed_extra | evidence:
        return None, f"{path}: Claude said {cls}, which nothing in the file or folder supports; dropped"
    try:
        conf = float(data.get("confidence", 0.5))
    except (TypeError, ValueError):
        conf = 0.5
    dt = data.get("doc_type") if data.get("doc_type") in DOC_TYPES else None
    tp = data.get("topic") if isinstance(data.get("topic"), str) else None
    return Opinion(cls=cls, doc_type=dt, topic=tp, confidence=min(MAX_CONFIDENCE, max(0.0, conf)),
                   reason=str(data.get("reason", ""))[:200]), None
