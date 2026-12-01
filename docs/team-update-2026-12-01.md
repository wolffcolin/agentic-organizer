# Team update, 2026-12-01

`main` now contains the extractor, the planner app (PR #1) and the shared local-model client. The organizer branch
is the one piece not on `main` yet. This file says what changed and what each person has open. Instructions are
written so that a Claude Code session can act on the section for its user; check with the user before doing a
cross-part task (marked **shared**).

## What changed (everyone)
- **`shared/orgllm/`**: one client for the local model (Ollama, `qwen3.5:4b`) and `claude -p`. Setup:
  `shared/orgllm/README.md`. `python -m orgllm up` starts Ollama if needed and warms the model (about 5 s).
  Measured on a 6 GB GPU: 4B runs at about 19 tokens/s; 9B spills to CPU, is slower and less accurate, so use 4B.
- **Extractor modes**: `rules` (default, offline), `hybrid`, `claude`, plus `local`, `hybrid-local` (rules, then the
  local model for leftover lines; nothing leaves the machine) and `auto` (hybrid-local, then Claude only when the
  local result cannot be trusted). Details: `extractor/README.md`.
- **Extractor inputs**: Canvas calendar feed (`.ics`, one record per course, path `feed.ics#CSCI561`) and
  calendar-grid PDFs (read by Claude as a file; skipped with a warning in offline modes).
- **Records** carry `items[].origin` (`rules` | `local` | `claude` | `ical`) and the report `_extractor` lists
  `local_calls`, `claude_calls` and `escalated` so the UI can show what left the machine.

## Decisions made
- The organizer and the extractor each write their own records file; the app **combines them by record id**
  (answer to the open question in PR #1). Take `class`, `proposed_name`, `proposed_folder`, `confidence`,
  `needs_user`, `question` from the organizer; take `items` from the extractor; keep records that exist on only one
  side (Canvas feed records have no organizer counterpart).

## Open: Gunnar (`app/`)
1. **Allow the new modes.** In `app/src/main/extractor.ts` add `'local'`, `'hybrid-local'` and `'auto'` to
   `EXTRACTOR_MODES`. Offer `hybrid-local` as the privacy-friendly choice. Update the privacy text in `README.md`:
   `hybrid`/`claude`/`auto` can send file text (and, for calendar-grid PDFs, the file) to `claude -p`.
2. **Start the local model before a local scan.** Add `ensureLocalModel()` as written in
   `shared/orgllm/INTEGRATION.md` and call it when the app opens and before a `local`/`hybrid-local`/`auto` scan.
   If it reports `ready: false`, show its `hint` in the "Needs attention" panel; the scan still works (rules fallback).
3. **Source paths for Canvas feed records** look like `canvas.ics#CSCI561`. Strip everything from `#` before opening
   the source file.
4. **shared: the combining step** (see Decisions). Proposed owner: Gunnar, since the app already consumes both outputs.
   It must tolerate records present on only one side and the extractor's extra top-level `_extractor` key.
5. Review `shared/handoff.schema.json` (listed as wanted in PR #1).
6. Show which files left the machine, from `_extractor.claude_calls` and `_extractor.escalated`.
7. **Bug: clicking a source file can freeze the app on Linux.** The `open-file` handler
   (`app/src/main/index.ts`, around lines 50-55) does `await shell.openPath(abs)`. On Linux that runs
   `xdg-open`, which can hang indefinitely when the desktop opener is slow or broken (seen with `kde-open5` for
   `.txt` files when the app was started from the VS Code snap terminal), and the renderer waits on that call
   forever. Fix: do not block on it. Race `openPath` against a timeout of a few seconds and return an error string
   such as "Could not open the file; it is at <path>" so the UI recovers, or fire it without awaiting the result.
   Add a unit test with a never-resolving fake. Workaround for running the app: start it from a normal terminal, or
   `env -u ELECTRON_RUN_AS_NODE -u GIO_MODULE_DIR npm run dev` (the first variable is what stops the window from
   opening at all inside the VS Code terminal).

## Open: Amari (`organizer/`)
1. `git merge main` into your branch (clean when tested), run your tests, then merge or open a PR.
2. **Two behaviours to check** on the fixture folder `extractor/tests/fixtures/semester`:
   - both syllabus files get a new name but `proposed_folder: null`, while the other files get a folder;
   - `DSCI475/announcement_nov8.txt` becomes `DSCI475_Announcement_Announcement_Nov8.txt` (word repeated).
3. **shared: class mapping.** Canvas titles carry the course (`[Fall 2026.CSCI561A.80270]`), and the extractor turns that
   into `CSCI561`; events with only numeric section ids need a `--class-map` entry. Agree with Colin on one
   alias file format ({alias: class}) that both tools read. The organizer already has `--class-map`.
4. Optional: `organizer/llm.py` `run_claude()` can call `orgllm.complete(prompt, "claude")`, and the rules-first
   hybrid flow can use `tier="local"` for unsure files like the extractor's `hybrid-local`.
5. Keep record ids equal to the extractor's (`"f" + sha1(relative path)[:8]`); the app joins on them.
6. Review `shared/handoff.schema.json`.

## Open: Colin (`extractor/`)
- Escalation and Canvas feed are done. Left: map the five Canvas events that only have numeric course ids, and merge
  Canvas entries that describe one thing twice (for example a calendar event and an assignment for the same
  presentation). Both need real data from the user's session.
