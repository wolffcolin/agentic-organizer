"""Second opinion from a model for files the rules are unsure about, through the team's shared client
(`shared/orgllm`: the local Qwen model through Ollama, or `claude -p`).

Only used in the model modes, and only for low-confidence files with readable text. What is sent:
the file's relative path, its title, the classes already known in the folder, and at most
EXCERPT_CHARS characters of its first page. On the local tier nothing leaves the machine.

Ground check: an answer is accepted only if its class is already known in the folder, is in the
class map, or appears in the file's own path, title or text. An invented class is dropped and the
file goes to the user instead. Any model failure (`orgllm.LLMError`) falls back to the rules.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

_SHARED = Path(os.environ.get("ORGANIZER_SHARED") or Path(__file__).resolve().parents[2] / "shared")
if str(_SHARED) not in sys.path:
    sys.path.insert(0, str(_SHARED))
try:
    import orgllm  # noqa: E402  (shared/orgllm: one client for every part)
except ImportError:  # the Docker sandbox ships without it: it only runs rules mode
    orgllm = None

from .classify import find_codes

EXCERPT_CHARS = 2500
TIMEOUT_S = {"local": 120, "claude": 120}
# A model's word alone never beats strong rule evidence; the small local model is trusted less.
MAX_CONFIDENCE = {"local": 0.75, "claude": 0.85}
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
    tier: str


# (prompt, tier) -> reply text. Tests pass a fake; the real one goes through orgllm.
Runner = Callable[[str, str], str]


def run_model(prompt: str, tier: str) -> str:
    if orgllm is None:
        raise RuntimeError("shared/orgllm is not available here")
    return orgllm.complete(prompt, tier, json=(tier == "local"), timeout=TIMEOUT_S[tier])


def tier_available(tier: str) -> bool:
    return orgllm is not None and orgllm.available(tier)


def ask(path: str, title: str | None, first_page: str, known: set[str], allowed_extra: set[str],
        *, tier: str = "claude", runner: Runner = run_model) -> tuple[Opinion | None, str | None]:
    """(opinion, warning). The opinion is None when the model failed or its class didn't pass the ground check."""
    name = "the local model" if tier == "local" else "Claude"
    prompt = PROMPT.format(known=", ".join(sorted(known)) or "(none yet)", path=path, title=title or "(none)",
                           excerpt=first_page[:EXCERPT_CHARS].strip() or "(no text)", types=", ".join(DOC_TYPES))
    try:
        raw = runner(prompt, tier)
    except Exception as e:  # orgllm.LLMError, or anything else: the model is a helper, never required
        return None, f"{path}: {name} unavailable ({e}); kept the rules' answer"
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        data = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict):
        return None, f"{path}: {name}'s reply was not JSON; kept the rules' answer"

    cls = data.get("class")
    cls = re.sub(r"[\s_-]", "", cls).upper() if isinstance(cls, str) and cls.strip() and cls.lower() != "null" else None
    evidence = set(find_codes(f"{path} {title or ''}", strict_case=False)) | set(
        find_codes(first_page, strict_case=True))
    if cls and cls not in known | allowed_extra | evidence:
        return None, f"{path}: {name} said {cls}, which nothing in the file or folder supports; dropped"
    try:
        conf = float(data.get("confidence", 0.5))
    except (TypeError, ValueError):
        conf = 0.5
    dt = data.get("doc_type") if data.get("doc_type") in DOC_TYPES else None
    tp = data.get("topic") if isinstance(data.get("topic"), str) else None
    return Opinion(cls=cls, doc_type=dt, topic=tp, confidence=min(MAX_CONFIDENCE[tier], max(0.0, conf)),
                   reason=str(data.get("reason", ""))[:200], tier=tier), None
