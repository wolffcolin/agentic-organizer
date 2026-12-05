# agentic-organizer

Student Folder Organizer (CSCI 598, Group 5). You point the agent at a messy school folder. It runs in a
read-only sandbox, proposes renames and moves, and pulls out deadlines and to-dos. Nothing changes until
you approve, and the approved deadlines become a weekly plan and a calendar file.

| Part | Owner | Directory |
| --- | --- | --- |
| Organizer (file readers, classifier, executor + undo) | Amari Bullock | `organizer/` |
| Extractor (deadlines, conflicts, local/Claude routing) | Colin Wolff | `extractor/` |
| Planner and interface (Electron app, weekly view, .ics) | Gunnar Bozentko | `app/` |

The JSON handoff shared by all three parts is defined in [`shared/handoff.schema.json`](shared/handoff.schema.json),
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
| `extractor` | Real deadlines from `extractor/` (no renames or moves until the organizer exists). |
| `real` | Organizer + executor. Not wired yet. |

To use the extractor, set up its venv once (see [`extractor/README.md`](extractor/README.md)), then:

```powershell
# PowerShell
$env:ORGANIZER_BACKEND = "extractor"; npm run dev
```
```bash
# bash
ORGANIZER_BACKEND=extractor npm run dev
```

Optional: `EXTRACTOR_MODE` = `rules` (default, offline, nothing leaves the machine) | `hybrid` | `claude`
(both send some file text to `claude -p`); `EXTRACTOR_PYTHON` and `EXTRACTOR_DIR` override where Python and the
extractor live (defaults: `extractor/.venv`, then `python` on PATH; `../extractor`). Try it on
`extractor/tests/fixtures/semester`.
