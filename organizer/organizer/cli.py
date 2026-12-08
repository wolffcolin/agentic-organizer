"""organizer scan <folder> [--mode rules|hybrid] [--class-map map.json] [--out records.json]
organizer apply <approved-plan.json> [--dry-run]
organizer undo <folder> [--log <undo log>]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import executor, sandbox
from .propose import target_of
from .scan import MODES, scan, validate


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # file names with non-ASCII characters must not crash on Windows
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(prog="organizer", description="Propose names and folders for school files.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help="dry run: propose a name and folder for every file; changes nothing")
    sc.add_argument("folder", type=Path)
    sc.add_argument("--mode", choices=MODES, default="rules",
                    help="rules: offline, no model (default). hybrid-local: unsure files also go to the local "
                         "model; nothing leaves the machine. hybrid: unsure files go to claude -p. auto: local "
                         "first, claude -p only when the local answer can't be used")
    sc.add_argument("--class-map", type=Path, help='JSON {"alias": "CLASS"}, e.g. {"Coding with AI Agents": "CSCI498"}')
    sc.add_argument("--class-map-json", help="the class map as a JSON string (used inside the sandbox)")
    sc.add_argument("--sandbox", action="store_true",
                    help="run the scan in the Docker sandbox: folder mounted read-only, no network (rules mode)")
    sc.add_argument("--out", type=Path, help="write records JSON here (default: stdout)")
    ap_apply = sub.add_parser("apply", help="make the moves in an approved plan (writes an undo log first)")
    ap_apply.add_argument("plan", type=Path, help="approvedPlan JSON from the app")
    ap_apply.add_argument("--dry-run", action="store_true", help="check the plan and list the moves; change nothing")
    ap_undo = sub.add_parser("undo", help="move the files of the last applied plan back and check their hashes")
    ap_undo.add_argument("folder", type=Path)
    ap_undo.add_argument("--log", type=Path, help="a specific undo log (default: the newest not yet undone)")
    args = ap.parse_args(argv)

    if args.cmd == "apply":
        try:
            plan = json.loads(args.plan.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            return _result({"ok": False, "moved": 0, "message": f"Could not read the plan: {e}"})
        return _result(executor.apply(plan, dry_run=args.dry_run))
    if args.cmd == "undo":
        if not args.folder.is_dir():
            return _result({"ok": False, "moved": 0, "message": f"not a folder: {args.folder}"})
        return _result(executor.undo(args.folder, log_path=args.log))

    if not args.folder.is_dir():
        print(f"not a folder: {args.folder}", file=sys.stderr)
        return 1
    cmap = json.loads(args.class_map.read_text(encoding="utf-8")) if args.class_map else None
    if args.class_map_json:
        cmap = json.loads(args.class_map_json)
    if args.sandbox:
        if args.mode != "rules":
            print("the sandbox has no network, so it runs rules mode only", file=sys.stderr)
            return 1
        try:
            payload = sandbox.scan_in_sandbox(args.folder, class_map=cmap)
        except sandbox.SandboxError as e:
            print(f"sandbox: {e}", file=sys.stderr)
            return 3
    else:
        payload = scan(args.folder, mode=args.mode, class_map=cmap)
    errs = validate(payload)
    if errs:
        print("schema errors:\n  " + "\n  ".join(errs), file=sys.stderr)
        return 2

    for r in payload["records"]:
        to = target_of(r) or "(keep)"  # full path after the change, even when only the name changes
        flag = "  ASK" if r["needs_user"] else ""
        print(f"{r['confidence']:.2f}  {r['class'] or '?':<8} {r['path']}  ->  {to}{flag}", file=sys.stderr)
    rep = payload["_organizer"]
    print(f"{rep['files']} files, {rep['pages_read']} of {rep['pages_total']} pages read, "
          f"{rep['asked_user']} to ask the user, {rep.get('local_calls', 0)} local model calls, "
          f"{rep['claude_calls']} Claude calls", file=sys.stderr)
    for w in rep["warnings"]:
        print(f"warning: {w}", file=sys.stderr)

    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


def _result(res: dict) -> int:
    """The app reads the JSON on stdout ({ok, moved, message}); people read the message on stderr."""
    print(res["message"], file=sys.stderr)
    for line in res.get("would_move", []):
        print(f"  {line}", file=sys.stderr)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
