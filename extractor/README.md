# Extractor (Colin)

Pulls deadlines, exams and to-dos out of school files (PDF / DOCX / TXT / MD)
and emits them in the shared handoff format (`../shared/handoff.schema.json`).
The extractor fills `class`, `summary`, `confidence` and `items`; it leaves
`proposed_name` / `proposed_folder` null for the Organizer.

## Run
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m extractor extract <file-or-folder>... --mode hybrid --out records.json
.venv/bin/python -m pytest
```
Modes: `rules` (offline, no model), `claude` (`claude -p` on the top retrieved chunks), `hybrid` (default: rules first, Claude only for prose lines the rules can't label or files where they found nothing; falls back to rules if Claude fails), `local` / `hybrid-local` (same, but the local Ollama model via [`shared/orgllm`](../shared/orgllm/README.md), so no file text leaves the machine), `auto` (opt-in: `hybrid-local`, then Claude only when the local result can't be trusted, see [Escalation](#escalation-and-calendar-grids)). Options: `--class CSCI498`, `--class-map map.json`, `--ref-date YYYY-MM-DD`.
A Canvas calendar feed (`.ics`, downloaded from Canvas > Calendar > Calendar Feed) is read like any other file:
`extract folder-with-feed/ --class-map map.json --tz America/Denver`. No model is involved. See [Canvas feed](#canvas-feed).
Put your own real files in `extractor/private/` (gitignored) and point the CLI at them.

## Scoring against your own labels
Write `gold.json` (kept private, next to your files): `{"syllabus.pdf": [{"text": "Midterm", "date": "2026-10-08"}]}`, then
`.venv/bin/python -m extractor.evaluate gold.json private/ --mode rules` prints precision/recall per file plus what was missed or extra.
An entry may add `"alternates": ["2026-09-17"]` for slots (any listed date counts). `tests/fixtures/gold.json` is the committed example; `tests/test_properties.py` also recovers 300 randomly generated syllabi exactly.

## Escalation and calendar grids
`--mode auto` runs rules, then the local model on lines the rules can't label, and asks Claude only when:
the local model errored, any of its items failed the ground check (it invented a date or quote), or it found nothing
in a file with 3+ dates. Claude then re-reads the same excerpts and its answer replaces the local one; if Claude also
fails you keep the rules' items and a warning. `_extractor.escalated` lists every file sent to Claude and why, and
`claude_calls` / `local_calls` list who read what, so the app can show what left the machine. It is never the default.

Calendar-grid PDFs (a Mon-Fri table) lose which cell belongs to which column when flattened to text, and no prompt can
recover that: Claude guessed every quiz one day early. So `claude`, `hybrid` and `auto` give Claude the PDF itself: a
temp folder holding only a copy of that file, with the Read tool as its only tool (no shell, no network, no other
files), and it reads the page visually. If that call fails it falls back to the flattened text in 300-line windows.
`rules`, `local` and `hybrid-local` skip grids with a warning, because their text never leaves the machine.
On the EBGN201 schedule: recall 0 (rules) -> 0.95 / precision 0.95, identical over three runs, ~14 s; the one miss is
a label ("Project 3" vs the gold's "Project 3 final"), not a date. Only PDFs are read this way.

## Canvas feed
- Each event becomes an item (`origin: "ical"`); the course comes from the title tag (`[Fall 2026.CSCI561A.80270]` ->
  `CSCI561`). Events that only carry numeric section ids need a `--class-map` entry (`{"82648": "CSCI583"}`); the
  warning in `_extractor` names the ids.
- One record per course, with path `feed.ics#CSCI561` (the part after `#` is the course, not a real file path).
- Times are converted from UTC to `--tz` / `ORGANIZER_TZ` (default America/Denver) so 11:59 pm stays on its day.
- Calendar notes ("No class", "Campus closed") are skipped and counted in the warnings.
- Canvas titles keep their full text ("L15 Quiz"). Only a title that is exactly a label ("Homework 2") is matched
  against the syllabus's "HW 2", so the same assignment in both appears once; a differing date goes through the usual
  conflict rule (each event's own last-modified stamp is its file date, so a moved Canvas date wins and cites both).
- Not done: matching a Canvas title that merely contains a label ("Project 4: Proposal") to a syllabus line.

## Comparing local models
`.venv/bin/python -m extractor.bench private/ --gold private/gold.json --models qwen3.5:4b qwen3.5:9b --mode hybrid-local -v`
prints precision/recall, seconds per call, tokens/s and items dropped by the ground check, per model.
A model that gives the wrong year is corrected from its own quote (our parser knows the semester); an invented
date or a quote that is not in the file is dropped by the ground check.

## Pipeline
read → chunk → **retrieve** (keyword/date-weighted scoring, no LLM) → extract (regex/date rules, and/or Claude) → **ground check** (every date must appear in its source; Claude items must quote the source verbatim) → **merge** across files → records + schema validation.

- Missing years are inferred from the semester header ("Fall 2026"), else the file's posted date / mtime; a weekday name ("Wednesday, Oct 14") picks the matching year.
- Relative dates ("next Friday") resolve from a `Posted:` header, else the file mtime.
- Conflicts: an explicit "moved/extended" statement wins, else the newer file; `sources` lists every file and `note` says why.
- Slots: a file that lists one label on 2-3 dates within ~5 days ("Checkpoint 1: Sep 15 or Sep 17") is offering slots, so you get one item at the earliest date with the others in `note`. Recurring items (monthly homework, weekly quizzes) stay separate. A real cross-file move still wins over slots.
- Undated to-dos ("TODO: study ch. 7 before the midterm") get the day before the next matching exam in the same class, citing the exam's file; if no exam is known they are listed as `unscheduled` in `_extractor` rather than given an invented date.
- `_extractor` (extra top-level key) carries warnings, dropped-ungrounded items and unscheduled to-dos.

## Not yet
Escalating on cross-file conflicts, image/OCR files, `.ics` export (Gunnar's app has one).
