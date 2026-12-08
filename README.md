# agentic-organizer

Student Folder Organizer (CSCI 598, Group 5). You point it at a messy school folder. It reads the folder without
changing anything, proposes renames and moves, and pulls out deadlines, exams and to-dos. Nothing changes until you
approve; then the approved files are moved (with undo), and the approved deadlines become a weekly plan and a
calendar file.

| Part | Owner | Directory |
| --- | --- | --- |
| Organizer (file readers, classifier, executor + undo) | Amari Bullock | `organizer/` |
| Extractor (deadlines, conflicts, local/Claude routing) | Colin Wolff | `extractor/` |
| Planner and interface (Electron app, weekly view, .ics) | Gunnar Bozentko | `app/` |
| Shared model client (local model and `claude -p`) | | `shared/orgllm/` |

The JSON handoff shared by all three parts is defined in [`shared/handoff.schema.json`](shared/handoff.schema.json),
with synthetic examples in [`shared/examples/sample-records.json`](shared/examples/sample-records.json).
**Do not commit real user files**: the repo is public. Real files for testing go in `<part>/private/`, which is
gitignored.

## Setup

Requires Node.js 20+ and Python 3.10+. The local model (Ollama) is optional; see
[`shared/orgllm/README.md`](shared/orgllm/README.md).

```bash
cd app && npm install && cd ..

# Once per Python part (Windows: .venv/Scripts/python, macOS/Linux: .venv/bin/python)
cd extractor && python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt && cd ..
cd organizer && python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt && cd ..
```

Run each Python part from its own directory; from the repo root `python -m organizer` finds the folder instead of
the package.

## Running the app

```bash
cd app
npm run dev      # launch the Electron app (mock data by default)
```

`ORGANIZER_BACKEND` picks where scan results come from:

| Value | Scan returns | Approve |
| --- | --- | --- |
| `mock` (default) | The synthetic records in `shared/examples/sample-records.json`. | Writes the plan only. |
| `extractor` | Real deadlines from `extractor/` only (no renames or moves). | Writes the plan only. |
| `real` | `organizer/` (renames and moves) and `extractor/` (deadlines) run side by side, combined by record id. If one of them fails, the other's results are shown with a warning. | **Moves the approved files** with the organizer's executor. |

Every backend also saves the approved plan as `approved-plan.json` in the app's data folder.

```powershell
# PowerShell
$env:ORGANIZER_BACKEND = "real"; npm run dev
```
```bash
# bash
ORGANIZER_BACKEND=real npm run dev
```

To try it, copy the synthetic fixtures somewhere outside the repo and scan the copy. In `real` mode Approve moves
files, so don't point it at `extractor/tests/fixtures/semester` itself (the tests depend on that layout):

```powershell
Copy-Item -Recurse extractor\tests\fixtures\semester $env:TEMP\semester-demo
```
```bash
cp -r extractor/tests/fixtures/semester /tmp/semester-demo
```

### Using it
1. **Pick folder**, then **Scan**. Scanning only reads the folder.
2. **Preview changes** lists the proposed renames and moves, and the deadlines, exams and to-dos found. Uncheck
   anything you don't want. Files the organizer is unsure about say what it wants to ask you and are never moved.
   Click a source file to open it.
3. **Approve** applies the checked moves (`real` only). **Undo last apply** moves them back.
4. **Weekly plan** shows the checked items by week; **Export .ics** saves them as a calendar file.

### How the pieces fit
**Combining** (`app/src/shared/combine.ts`): file fields (`class`, `proposed_name`, `proposed_folder`,
`confidence`, `needs_user`, `question`, `summary`) come from the organizer, `items` from the extractor, and a record
only one tool produced is kept (Canvas feed records, images). If the organizer found no class but the extractor did,
the extractor's class is shown so the deadlines keep their course; the file still asks the user and is not moved.

**Approve and Undo (`real`)**: the app runs `python -m organizer apply <plan>` on the folder it just scanned.
The executor checks every move first and moves nothing if any one is unsafe (outside the folder, missing source,
target already there), writes an undo log to `<folder>/.organizer/` before the first move, never overwrites, and
rolls back if a move fails halfway. "Undo last apply" runs `python -m organizer undo <folder>`, which moves the files
back and checks each one's hash. After an apply, Approve stays off until you undo or scan again, since the
proposals no longer match the folder.

**What left this computer**: after every real scan the preview says either "Nothing left this computer" or lists the
files sent to Claude (from the extractor's `_extractor.claude_calls` / `escalated`, with the reason when `auto`
escalated a file) and the unsure files the organizer sent (`_organizer.claude_files` / `escalated`; just the count
from organizers that don't list them).

**Local model**: with `EXTRACTOR_MODE` = `local`, `hybrid-local` or `auto` (or `ORGANIZER_MODE` = `hybrid-local` or
`auto`), the app runs `python -m orgllm up` when it
opens and again before each scan (starts Ollama and loads `qwen3.5:4b`, see
[`shared/orgllm/README.md`](shared/orgllm/README.md)). If the model isn't ready the scan still runs and "Needs
attention" says how to fix it; in `auto` the lines the model would have read go to Claude instead.

### Settings
Environment variables, defaults in brackets. **Privacy:** `rules`, `local` and `hybrid-local` never send file text
off the computer; `hybrid`, `claude` and `auto` can send it to `claude -p`.

| Variable | Meaning |
| --- | --- |
| `ORGANIZER_BACKEND` | [`mock`] `mock`, `extractor` or `real` (see above). |
| `EXTRACTOR_MODE` | [`rules`] offline. `hybrid-local` (recommended with a model) and `local` use the local model via `shared/orgllm`; nothing leaves the machine in these three. `hybrid`, `claude` and `auto` can send file text, and calendar-grid PDFs as files, to `claude -p` (`auto` only when the local model's answer can't be trusted). |
| `ORGANIZER_MODE` | [`rules`] offline. Files the rules are unsure about get a model's second opinion: `hybrid-local` (recommended with a model) uses the local model, so nothing leaves the machine; `hybrid` sends up to 2,500 characters of page one to `claude -p`; `auto` tries the local model first and sends to `claude -p` only when its answer can't be used. |
| `EXTRACTOR_DIR`, `ORGANIZER_DIR` | Where each part lives [`../extractor`, `../organizer`]. |
| `EXTRACTOR_PYTHON`, `ORGANIZER_PYTHON` | Python to run it with [that part's `.venv`, then `python` on PATH]. |

## Tests

All of them take seconds.

```bash
cd app && npm test && npm run typecheck
cd extractor && .venv/Scripts/python -m pytest
cd organizer && .venv/Scripts/python -m pytest
```

The app's integration tests (organizer + extractor on the fixtures, and apply/undo on a copy of them) run only when
the Python parts they use have their `.venv`; otherwise they are skipped. `ORGANIZER_DIR` can point them at an
organizer checkout elsewhere.

## Each part on its own
- [`organizer/README.md`](organizer/README.md): `python -m organizer scan <folder>`, `apply <plan.json>`,
  `undo <folder>`, and the Docker sandbox (`--sandbox`).
- [`extractor/README.md`](extractor/README.md): `python -m extractor extract <folder> --mode rules`, Canvas feeds,
  and the gold-file scorer.
- [`shared/orgllm/README.md`](shared/orgllm/README.md): local model setup and `python -m orgllm status`.
