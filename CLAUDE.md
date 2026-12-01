# Student Folder Organizer: notes for Claude Code

Three people, three parts, one repo (public). Read `README.md` for the product and
`docs/team-update-2026-12-01.md` for what is open right now (it has a section per person; do the one for the
person you are working for).

| Part | Owner | Dir | Run from that dir |
| --- | --- | --- | --- |
| Organizer (readers, classifier, executor, undo) | Amari Bullock | `organizer/` | `python -m organizer scan <folder> --out records.json` |
| Extractor (deadlines, conflicts, model routing) | Colin Wolff | `extractor/` | `python -m extractor extract <folder> --mode rules --out records.json` |
| Planner and interface (Electron app, weekly view, .ics) | Gunnar Bozentko | `app/` | `npm run dev` |

## Rules that matter
- **Never commit real user files** (the repo is public). Real PDFs, `.ics` feeds and gold files go in
  `<part>/private/`, which is gitignored. Tests use the synthetic fixtures in `extractor/tests/fixtures/`.
- **Run Python parts from their own directory.** From the repo root `python -m organizer` resolves to the folder and
  fails. Each part has its own venv: `python -m venv .venv`, then `.venv/bin/pip install -r requirements.txt`
  (`.venv/Scripts/...` on Windows). Tests: `.venv/bin/python -m pytest`. App: `npm install`, `npm test`, `npm run typecheck`.
- **The contract is `shared/handoff.schema.json`.** One record per file; the organizer fills the file-level fields
  (`class`, `proposed_name`, `proposed_folder`, `needs_user`, `question`), the extractor fills `items`. Record ids are
  `"f" + sha1(relative path)[:8]` in both tools, so records can be joined by id. Validate any output against the schema.
- **Models go through `shared/orgllm/` only.** `orgllm.complete(prompt, tier="local"|"claude")`. Do not call Ollama or
  `claude` directly. Setup, env vars and how to wire it into your part: `shared/orgllm/README.md` and
  `shared/orgllm/INTEGRATION.md`. Check it with `cd shared && python -m orgllm status`.
- **Privacy by mode.** `rules`, `local`, `hybrid-local` never send file text off the machine. `claude`, `hybrid` and
  `auto` can (`auto` only when the local model failed, and it lists every escalation in `_extractor.escalated`).
  Calendar-grid PDFs are sent to Claude as a file in those three modes. Rules is the default everywhere.
- **A model is a helper, never required.** Catch `orgllm.LLMError` and fall back to rules. Ground-check anything a
  model returns against the source file (the extractor drops dates and quotes that are not in the file).
- **Nothing moves or deletes files without the user's approval.** Scans are read-only dry runs.

## Workflow
- Branch from `main`, keep branches short-lived, open a PR into `main`, and `git merge main` into your branch before
  you push. No force-pushes to `main` or to someone else's branch. Delete your branch after it is merged.
- Run the tests of the parts you touched before pushing. All of them are fast.
