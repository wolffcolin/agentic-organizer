"""organizer scan <folder> [--mode rules|hybrid] [--class-map map.json] [--out records.json]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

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
                    help="rules: offline (default). hybrid: unsure files also go to claude -p")
    sc.add_argument("--class-map", type=Path, help='JSON {"alias": "CLASS"}, e.g. {"Coding with AI Agents": "CSCI498"}')
    sc.add_argument("--out", type=Path, help="write records JSON here (default: stdout)")
    args = ap.parse_args(argv)

    if not args.folder.is_dir():
        print(f"not a folder: {args.folder}", file=sys.stderr)
        return 1
    cmap = json.loads(args.class_map.read_text(encoding="utf-8")) if args.class_map else None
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
          f"{rep['asked_user']} to ask the user, {rep['claude_calls']} Claude calls", file=sys.stderr)
    for w in rep["warnings"]:
        print(f"warning: {w}", file=sys.stderr)

    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
