"""Executor: apply an approved plan, and undo it.

The only part of the system that changes files, and only the moves the user approved in the app
(`approvedPlan` in shared/handoff.schema.json). Safety rules, in order:

1. Check every move before touching anything. One bad move (path outside the folder, missing
   source, existing target, two moves to one place) rejects the whole plan and nothing moves.
2. Write the undo log, with each file's SHA-256, before the first move. The log is rewritten after
   every move, so even a crash halfway leaves a log that undo can use.
3. Never overwrite. A move whose target appeared in the meantime fails, and the moves already made
   in this run are rolled back.
4. Undo moves every file back, removes the folders the executor created if they are empty again,
   and checks each file's hash against the log.

Undo logs live in <root>/.organizer/, which the scanner never lists.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

LOG_DIR = ".organizer"


class PlanError(Exception):
    """The plan cannot be applied as given; nothing was changed."""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _inside(root: Path, rel: str, what: str) -> Path:
    """Resolve a plan path and make sure it stays inside root."""
    if not isinstance(rel, str) or not rel.strip():
        raise PlanError(f"{what} is empty")
    p = PurePosixPath(rel.replace("\\", "/"))
    if p.is_absolute() or ":" in rel or ".." in p.parts:
        raise PlanError(f"{what} '{rel}' must be a path inside the folder")
    if p.parts and p.parts[0] == LOG_DIR:
        raise PlanError(f"{what} '{rel}' points into the undo-log folder")
    full = (root / Path(*p.parts)).resolve()
    if full != root and root not in full.parents:
        raise PlanError(f"{what} '{rel}' leaves the folder")
    return full


def check_plan(plan: dict) -> tuple[Path, list[dict]]:
    """Validate the whole plan; return (root, moves with absolute paths). Raises PlanError."""
    if not isinstance(plan, dict) or "root" not in plan or not isinstance(plan.get("approved_moves"), list):
        raise PlanError("plan needs 'root' and an 'approved_moves' list")
    root = Path(plan["root"]).resolve()
    if not root.is_dir():
        raise PlanError(f"folder not found: {root}")

    moves, problems = [], []
    sources, targets = set(), set()
    for i, m in enumerate(plan["approved_moves"]):
        try:
            if not isinstance(m, dict):
                raise PlanError(f"move {i} is not an object")
            mid = str(m.get("id", f"move-{i}"))
            src = _inside(root, m.get("from"), f"move {mid}: from")
            dst = _inside(root, m.get("to"), f"move {mid}: to")
            if src.is_symlink() or not src.is_file():
                raise PlanError(f"move {mid}: '{m['from']}' is not a file in the folder")
            same_file = dst.exists() and os.path.samefile(src, dst)  # a case-only rename on Windows/macOS
            if dst.exists() and not same_file:
                raise PlanError(f"move {mid}: '{m['to']}' already exists; nothing is ever overwritten")
            if m["from"] == m["to"]:
                raise PlanError(f"move {mid}: from and to are the same")
            if str(src).casefold() in sources:
                raise PlanError(f"move {mid}: '{m['from']}' is moved twice")
            if str(dst).casefold() in targets:
                raise PlanError(f"move {mid}: two files would land on '{m['to']}'")
            sources.add(str(src).casefold())
            targets.add(str(dst).casefold())
            moves.append({"id": mid, "from": m["from"], "to": m["to"], "src": src, "dst": dst})
        except PlanError as e:
            problems.append(str(e))
    if problems:
        raise PlanError("; ".join(problems))
    return root, moves


def _write_log(path: Path, log: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(log, indent=2), encoding="utf-8")
    os.replace(tmp, path)  # atomic: the log on disk is always complete


def _make_dirs(d: Path, root: Path, created: list[str]) -> None:
    missing = []
    while d != root and not d.exists():
        missing.append(d)
        d = d.parent
    for m in reversed(missing):
        m.mkdir()
        created.append(m.relative_to(root).as_posix())


def apply(plan: dict, *, dry_run: bool = False) -> dict:
    """Apply an approved plan. Returns the app's ApplyResult: {ok, moved, message} plus log and problems."""
    try:
        root, moves = check_plan(plan)
    except PlanError as e:
        return {"ok": False, "moved": 0, "message": f"Nothing was changed: {e}", "problems": [str(e)]}
    if not moves:
        return {"ok": True, "moved": 0, "message": "No moves were approved; nothing was changed."}
    if dry_run:
        lines = [f"{m['from']} -> {m['to']}" for m in moves]
        return {"ok": True, "moved": 0, "message": f"Dry run: {len(moves)} move(s) would be made.", "would_move": lines}

    log_dir = root / LOG_DIR
    log_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    log_path = log_dir / f"undo-{stamp}.json"
    log = {"root": str(root), "applied_at": _now(), "status": "applying", "created_dirs": [],
           "moves": [{"id": m["id"], "from": m["from"], "to": m["to"], "sha256": sha256(m["src"]),
                      "size": m["src"].stat().st_size, "status": "pending"} for m in moves]}
    _write_log(log_path, log)  # before the first move

    done = 0
    for m, entry in zip(moves, log["moves"]):
        try:
            _make_dirs(m["dst"].parent, root, log["created_dirs"])
            if m["dst"].exists() and not os.path.samefile(m["src"], m["dst"]):
                raise FileExistsError(f"'{m['to']}' appeared after the plan was checked")
            os.rename(m["src"], m["dst"])
        except OSError as e:
            log["status"] = "failed"
            _write_log(log_path, log)
            back = undo(root, log_path=log_path)
            return {"ok": False, "moved": 0, "log": str(log_path),
                    "message": f"Stopped at {m['from']} ({e}). The {done} move(s) before it were undone: "
                               f"{back['message']}", "problems": [str(e)] + back.get("problems", [])}
        entry["status"] = "moved"
        done += 1
        _write_log(log_path, log)

    log["status"] = "applied"
    _write_log(log_path, log)
    return {"ok": True, "moved": done, "log": str(log_path),
            "message": f"Moved {done} file(s). Undo restores them (log: {LOG_DIR}/{log_path.name})."}


def latest_log(root: Path) -> Path | None:
    """The newest undo log that has not been undone yet."""
    logs = sorted((Path(root) / LOG_DIR).glob("undo-*.json"), reverse=True)
    for p in logs:
        try:
            if json.loads(p.read_text(encoding="utf-8")).get("status") in ("applied", "applying", "failed"):
                return p
        except (OSError, json.JSONDecodeError):
            continue
    return None


def undo(root: Path, *, log_path: Path | None = None) -> dict:
    """Move every file in the log back, newest move first, and check each file's hash."""
    root = Path(root).resolve()
    log_path = log_path or latest_log(root)
    if log_path is None:
        return {"ok": True, "moved": 0, "message": "Nothing to undo."}
    log = json.loads(Path(log_path).read_text(encoding="utf-8"))

    restored, problems = 0, []
    for entry in reversed(log["moves"]):
        if entry["status"] != "moved":
            continue
        src = root / Path(*PurePosixPath(entry["to"]).parts)    # where the file is now
        dst = root / Path(*PurePosixPath(entry["from"]).parts)  # where it came from
        if not src.is_file():
            problems.append(f"{entry['to']} is gone; could not restore {entry['from']}")
            continue
        if dst.exists() and not os.path.samefile(src, dst):
            problems.append(f"{entry['from']} is occupied by another file; left {entry['to']} where it is")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.rename(src, dst)
        entry["status"] = "undone"
        restored += 1
        if sha256(dst) != entry["sha256"]:
            problems.append(f"{entry['from']} was restored but its contents changed since it was moved")
        _write_log(Path(log_path), log)

    for rel in reversed(log.get("created_dirs", [])):
        d = root / Path(*PurePosixPath(rel).parts)
        try:
            d.rmdir()  # only succeeds when empty, so the user's own files are never removed
        except OSError:
            pass

    log["status"] = "undone" if not problems else "partly-undone"
    log["undone_at"] = _now()
    _write_log(Path(log_path), log)
    msg = f"Restored {restored} file(s); every hash matches." if not problems else (
        f"Restored {restored} file(s) with {len(problems)} problem(s): " + "; ".join(problems))
    return {"ok": not problems, "moved": restored, "message": msg, "problems": problems, "log": str(log_path)}
