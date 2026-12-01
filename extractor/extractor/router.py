"""Routes each file through rules and/or Claude, then grounds and merges.

modes:
  rules   offline; retrieval + regex/date rules only
  claude  Claude on the top retrieved chunks only
  hybrid  rules first; Claude only for lines the rules couldn't label, or when
          the rules found nothing
  local   the local model (Ollama, via shared/orgllm) on the top retrieved chunks only
  hybrid-local  like hybrid, but the leftovers go to the local model, so no file text leaves the machine
  auto    hybrid-local, then Claude only when that failed: the local model errored, its items failed the ground
          check, or it found nothing in a file full of dates. Opt-in: it can send file text to Claude, and
          report["escalated"] lists every file that was.

Calendar-grid PDFs (a Mon-Fri table flattened to text) cannot be read by rules, so claude, hybrid and auto send
them to Claude whole; rules, local and hybrid-local skip them with a warning, because their text never leaves.
"""
from __future__ import annotations

from .llm import ClaudeError, call_claude, call_local, extract_claude, extract_grid_pdf
from .merge import merge_items, resolve_todos
from .models import Chunk, Doc, Item
from .retrieval import make_chunks, retrieve
from .dates import find_dates
from .rules import extract_rules, is_grid_layout
from .verify import filter_grounded, is_grounded

MODES = ("rules", "claude", "hybrid", "local", "hybrid-local", "auto")
TIER_OF = {"claude": "claude", "hybrid": "claude", "local": "local", "hybrid-local": "local", "auto": "local"}
CLAUDE_TOP_K = 6


def _chunks_around(doc: Doc, line_nos: list[int], pad: int = 2) -> list[Chunk]:
    lines = doc.lines
    spans: list[list[int]] = []
    for i in sorted(set(line_nos)):
        s, e = max(0, i - pad), min(len(lines), i + pad + 1)
        if spans and s <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], e)
        else:
            spans.append([s, e])
    return [Chunk(s, e, "\n".join(lines[s:e])) for s, e in spans]


GRID_WINDOW_LINES = 300     # a flattened calendar grid goes to Claude whole, in windows of this many lines
MANY_DATES = 3              # a file with this many dates where nothing was found is suspicious


def _grid_chunks(doc: Doc) -> list[Chunk]:
    lines = doc.lines
    return [Chunk(i, min(i + GRID_WINDOW_LINES, len(lines)), "\n".join(lines[i:i + GRID_WINDOW_LINES]))
            for i in range(0, len(lines), GRID_WINDOW_LINES)]


def _ask(doc: Doc, chunks: list[Chunk], call, tier: str, report: dict, grid: bool = False) -> list[Item]:
    items = extract_claude(doc, chunks, call=call, origin=tier, grid=grid)
    report.setdefault(f"{tier}_calls", []).append(doc.path)
    return items


def extract_doc(doc: Doc, mode: str, call=None, report: dict | None = None, claude_call=None) -> list[Item]:
    """`call` is the model of the mode's tier; `claude_call` is Claude when it is a second step (mode auto)."""
    report = report if report is not None else {}
    if doc.items is not None:           # structured source (Canvas feed): nothing to read, no model
        report.setdefault("warnings", []).extend(doc.warnings)
        return list(doc.items)
    tier = TIER_OF.get(mode)
    call = call or (call_local if tier == "local" else call_claude)
    claude_call = claude_call or call_claude if mode == "auto" else call
    llm_only = mode in ("claude", "local")
    claude_ok = mode in ("claude", "hybrid", "auto")
    items: list[Item] = []
    uncovered: list[int] = []
    grid = is_grid_layout(doc)
    if not llm_only:
        items, uncovered = extract_rules(doc)

    if grid:
        # Text extraction loses which cell belongs to which date, so rules can't read these. Claude can, and a
        # grid is small, so it gets the whole file. Modes that keep text on the machine skip it and say so.
        if claude_ok:
            ask = claude_call if mode == "auto" else call
            try:
                try:
                    if not doc.abs_path.lower().endswith(".pdf") or doc.items is not None:
                        raise ClaudeError("not a PDF")
                    items += extract_grid_pdf(doc, call=ask)      # Claude looks at the page: columns are known
                    report.setdefault("claude_calls", []).append(doc.path)
                except ClaudeError:
                    for ch in _grid_chunks(doc):                  # fallback: the flattened text, column order lost
                        items += _ask(doc, [ch], ask, "claude", report, grid=True)
                if mode == "auto":
                    report.setdefault("escalated", []).append({"file": doc.path, "reason": "calendar grid"})
            except ClaudeError as e:
                if mode == "claude":
                    raise
                report.setdefault("warnings", []).append(f"{doc.path}: calendar grid needs Claude, which failed ({e})")
        else:
            report.setdefault("warnings", []).append(
                f"{doc.path}: calendar-grid layout detected; its dates can only be read with Claude "
                f"(modes claude, hybrid, auto), so none were extracted")
        return items

    if llm_only:
        chunks = retrieve(doc, top_k=CLAUDE_TOP_K)
    elif tier and (uncovered or not items):
        chunks = _chunks_around(doc, uncovered) if uncovered else retrieve(doc, top_k=CLAUDE_TOP_K)
    else:
        chunks = []
    if not chunks:
        return items
    name = "Local model" if tier == "local" else "Claude"
    try:
        got = _ask(doc, chunks, call, tier, report)
    except ClaudeError as e:
        if llm_only:
            raise
        if mode == "auto":
            return items + _escalate(doc, chunks, claude_call, report, f"local model failed ({e})", [])
        report.setdefault("warnings", []).append(f"{doc.path}: {name} unavailable, rules only ({e})")
        return items
    if mode == "auto":
        bad = [i for i in got if not is_grounded(i, doc)]
        reason = (f"{len(bad)} local item(s) failed the ground check" if bad else
                  f"nothing found but {n_dates(doc)} dates in the file" if not items and not got
                  and n_dates(doc) >= MANY_DATES else None)
        if reason:
            return items + _escalate(doc, chunks, claude_call, report, reason, [i for i in got if i not in bad])
    return items + got


def n_dates(doc: Doc) -> int:
    return len(find_dates(doc.text, doc.ref_date, doc.doc_date))


def _escalate(doc: Doc, chunks: list[Chunk], claude_call, report: dict, reason: str, keep: list[Item]) -> list[Item]:
    """Second opinion from Claude on the same excerpts; falls back to what the local model got right."""
    report.setdefault("escalated", []).append({"file": doc.path, "reason": reason})
    try:
        return _ask(doc, chunks, claude_call, "claude", report)
    except ClaudeError as e:
        report.setdefault("warnings", []).append(f"{doc.path}: escalation to Claude failed ({e}); kept the local result")
        return keep


def run(docs: list[Doc], mode: str = "hybrid", call=None, claude_call=None) -> tuple[list[Item], dict]:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    report: dict = {"mode": mode, "warnings": [], "dropped_ungrounded": [], "unscheduled": []}
    by_path = {d.path: d for d in docs}
    classes = {d.path: d.cls for d in docs}
    raw: list[Item] = []
    for d in docs:
        raw += extract_doc(d, mode, call=call, report=report, claude_call=claude_call)
    grounded, bad = filter_grounded(raw, by_path)
    report["dropped_ungrounded"] = [f"{b.source}: {b.text} {b.date}" for b in bad]
    merged, warns = merge_items(grounded, classes)
    final, unscheduled = resolve_todos(merged, classes)
    report["warnings"] += warns
    report["unscheduled"] = [f"{u.source}: {u.text}" for u in unscheduled]
    final.sort(key=lambda i: (i.date, i.text))
    return final, report
