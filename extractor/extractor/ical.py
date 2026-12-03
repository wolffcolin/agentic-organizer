"""Canvas calendar feed (.ics) -> items. Deterministic, no model, nothing leaves the machine.

Canvas puts the course in the title: "L15 Quiz [Fall 2026.CSCI561A.80270]" (code and section), or only numeric
course ids ("[82648.202680, 82649.202680]") for cross-listed courses. The code is turned into a class like
CSCI561; ids need a `--class-map` entry ({"82648": "CSCI583"}), otherwise the item has no class.

One virtual Doc per course (path "feed.ics#CSCI561") so merging and de-duplication against syllabi work per
class. Items carry origin "ical" (the date is structured data from the feed, so the ground check lets it through).
Each event's own LAST-MODIFIED/DTSTAMP is its "file date": when a syllabus and the feed disagree, the newer wins,
like any other pair of sources.

Timed events are UTC in the feed; they are converted to the student's time zone (default America/Denver,
`ORGANIZER_TZ` or --tz to change), because 23:59 local is the next day in UTC.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from .models import Doc, Item
from .rules import _item_type

DEFAULT_TZ = "America/Denver"
TAG_RE = re.compile(r"\s*\[([^\]]*)\]\s*$")
# Calendar notes, not work for the student
NOT_WORK_RE = re.compile(r"\b(no class|class (?:is )?(?:cancel+ed|canceled)|campus (?:is )?closed|holiday|"
                         r"office hours|break)\b", re.I)
CODE_RE = re.compile(r"^([A-Z]{2,4})(\d{3})[A-Z]*$")


@dataclass
class Event:
    uid: str
    title: str
    tag: str | None
    day: date
    time: str | None
    stamp: date | None
    url: str | None
    raw_summary: str


def _unfold(text: str) -> list[str]:
    return re.sub(r"\r?\n[ \t]", "", text).splitlines()


def _unescape(s: str) -> str:
    return re.sub(r"\\([,;\\nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), s)


def _parse_dt(value: str, params: str, tz) -> tuple[date, str | None]:
    v = value.strip()
    if len(v) == 8 or "VALUE=DATE" in params and "T" not in v:       # all-day: no time, no zone shift
        return datetime.strptime(v[:8], "%Y%m%d").date(), None
    utc = v.endswith("Z")
    dt = datetime.strptime(v.rstrip("Z"), "%Y%m%dT%H%M%S")
    if utc:
        dt = dt.replace(tzinfo=timezone.utc).astimezone(tz)
    return dt.date(), dt.strftime("%H:%M")


def parse_events(text: str, tz_name: str | None = None) -> list[Event]:
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(tz_name or os.environ.get("ORGANIZER_TZ") or DEFAULT_TZ)
    events: list[Event] = []
    cur: dict | None = None
    for line in _unfold(text):
        if line.startswith("BEGIN:VEVENT"):
            cur = {}
        elif line.startswith("END:VEVENT") and cur is not None:
            if "DTSTART" in cur and "SUMMARY" in cur:
                day, tm = _parse_dt(cur["DTSTART"][1], cur["DTSTART"][0], tz)
                stamp = cur.get("LAST-MODIFIED") or cur.get("DTSTAMP")
                raw = _unescape(cur["SUMMARY"][1]).strip()
                m = TAG_RE.search(raw)
                events.append(Event(
                    uid=cur.get("UID", ("", ""))[1], title=(raw[:m.start()] if m else raw).strip(),
                    tag=m.group(1) if m else None, day=day, time=tm,
                    stamp=_parse_dt(stamp[1], stamp[0], tz)[0] if stamp else None,
                    url=cur.get("URL", ("", None))[1], raw_summary=raw))
            cur = None
        elif cur is not None and ":" in line:
            head, _, value = line.partition(":")
            name, _, params = head.partition(";")
            cur.setdefault(name.upper(), (params.upper(), value))
    return events


def course_of(tag: str | None, class_map: dict[str, str] | None = None) -> str | None:
    """'Fall 2026.CSCI561A.80270' -> CSCI561; '82648.202680, 82649.202680' -> class_map lookup or None."""
    cmap = class_map or {}
    if not tag:
        return None
    parts = [p.strip() for p in re.split(r"[.,]", tag) if p.strip()]
    for p in parts:
        if p in cmap:
            return cmap[p]
    for p in parts:
        m = CODE_RE.match(p.upper())
        if m:
            code = f"{m.group(1)}{m.group(2)}"
            return cmap.get(code, code)
    return None


def load_ics_docs(path: Path, root: Path, *, class_map: dict[str, str] | None = None,
                  tz_name: str | None = None, cls: str | None = None) -> list[Doc]:
    text = path.read_text(encoding="utf-8", errors="replace")
    rel = path.relative_to(root).as_posix() if root in path.parents or root == path.parent else path.name
    by_cls: dict[str | None, list[Event]] = {}
    skipped: list[str] = []
    for ev in parse_events(text, tz_name):
        if NOT_WORK_RE.search(ev.title):
            skipped.append(ev.title)
            continue
        by_cls.setdefault(cls or course_of(ev.tag, class_map), []).append(ev)
    notes = []
    if skipped:
        notes.append(f"{rel}: skipped {len(skipped)} calendar notes that are not work ({'; '.join(skipped[:3])})")
    if None in by_cls:
        ids = sorted({p for e in by_cls[None] for p in re.split(r"[.,]\s*", e.tag or "") if p.isdigit() and len(p) == 5})
        notes.append(f"{rel}: {len(by_cls[None])} events have no course code (course ids {', '.join(ids) or '?'}); "
                     f"add them to --class-map, e.g. {{\"{ids[0] if ids else '12345'}\": \"CSCI583\"}}, to file them under a class")
    docs = []
    for c, evs in sorted(by_cls.items(), key=lambda kv: (kv[0] is None, kv[0] or "")):
        vpath = f"{rel}#{c or 'unassigned'}"
        stamp = max((e.stamp for e in evs if e.stamp), default=date.today())
        doc = Doc(path=vpath, abs_path=str(path), text="\n".join(e.raw_summary for e in evs),
                  doc_date=stamp, ref_date=stamp, cls=c)
        doc.items = [Item(_item_type(e.title), e.title, e.day, vpath, quote=e.raw_summary, time=e.time,
                          confidence=0.95, origin="ical", doc_date=e.stamp or stamp) for e in evs]
        docs.append(doc)
    if docs:
        docs[0].warnings += notes
    return docs
