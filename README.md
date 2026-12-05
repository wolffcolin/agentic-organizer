# agentic-organizer

Student Folder Organizer (CSCI 598, Group 5). You point the agent at a messy school folder. It runs in a
read-only sandbox, proposes renames and moves, and pulls out deadlines and to-dos. Nothing changes until
you approve, and the approved deadlines become a weekly plan and a calendar file.

| Part | Owner | Directory |
| --- | --- | --- |
| Organizer (file readers, classifier, executor + undo) | Amari Bullock | `organizer/` |
| Extractor (deadlines, conflicts, local/Claude routing) | Colin Wolff | `extractor/` |
| Planner and interface (Electron app, weekly view, .ics) | Gunnar Bozentko | `app/` |

The JSON handoff shared by all three parts is drafted in [`shared/handoff.schema.json`](shared/handoff.schema.json),
with synthetic examples in [`shared/examples/sample-records.json`](shared/examples/sample-records.json).
**Do not commit real user files.**

## Running the app

Requires Node.js 20+.

```bash
cd app
npm install
npm run dev      # launch the Electron app (uses mock data by default)
npm test         # unit tests
```

`ORGANIZER_BACKEND` picks where scan results come from. None of them modify files yet: Approve only writes
`approved-plan.json` to the app's data folder.

| Value | Scan returns |
| --- | --- |
| `mock` (default) | The synthetic records in `shared/examples/sample-records.json`. |
| `extractor` | Real deadlines from `extractor/` only (no renames or moves). |
| `real` | `organizer/` (renames and moves) and `extractor/` (deadlines) run side by side, combined by record id. If one of them fails, the other's results are shown with a warning. Apply goes through the executor once it exists. |

Set up the venv of each part you use once (see [`extractor/README.md`](extractor/README.md) and
[`organizer/README.md`](organizer/README.md)), then:

```powershell
# PowerShell
$env:ORGANIZER_BACKEND = "real"; npm run dev
```
```bash
# bash
ORGANIZER_BACKEND=real npm run dev
```

Try it on `extractor/tests/fixtures/semester`.

**Combining** (`app/src/shared/combine.ts`): file fields (`class`, `proposed_name`, `proposed_folder`,
`confidence`, `needs_user`, `question`, `summary`) come from the organizer, `items` from the extractor, and a record
only one tool produced is kept (Canvas feed records, images). If the organizer found no class but the extractor did,
the extractor's class is shown so the deadlines keep their course; the file still asks the user and is not moved.

**What left this computer**: after every real scan the preview says either "Nothing left this computer" or lists the
files sent to Claude (from the extractor's `_extractor.claude_calls` / `escalated`, with the reason when `auto`
escalated a file) and the unsure files the organizer sent (`_organizer.claude_files` / `escalated`; just the count
from organizers that don't list them).

**Local model**: with `EXTRACTOR_MODE` = `local`, `hybrid-local` or `auto`, the app runs `python -m orgllm up` when it
opens and again before each scan (starts Ollama and loads `qwen3.5:4b`, see
[`shared/orgllm/README.md`](shared/orgllm/README.md)). If the model isn't ready the scan still runs and "Needs
attention" says how to fix it; in `auto` the lines the model would have read go to Claude instead.

Optional settings (defaults in brackets):

| Variable | Meaning |
| --- | --- |
| `EXTRACTOR_MODE` | [`rules`] offline. `hybrid-local` (recommended with a model) and `local` use the local model via `shared/orgllm`; nothing leaves the machine in these three. `hybrid`, `claude` and `auto` can send file text, and calendar-grid PDFs as files, to `claude -p` (`auto` only when the local model's answer can't be trusted). |
| `ORGANIZER_MODE` | [`rules`] offline. `hybrid` sends up to 2,500 characters of page one of unsure files to `claude -p`. |
| `EXTRACTOR_DIR`, `ORGANIZER_DIR` | Where each part lives [`../extractor`, `../organizer`]. |
| `EXTRACTOR_PYTHON`, `ORGANIZER_PYTHON` | Python to run it with [that part's `.venv`, then `python` on PATH]. |
