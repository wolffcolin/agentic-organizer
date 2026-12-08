# Organizer (Amari)

Looks at every file in a messy school folder, decides which course it belongs to and what kind of
document it is, and proposes a clear name and a course folder for it, e.g.
`CSCI 575 Course Notes/Lecture7.pdf` → `CSCI575/LectureNotes/CSCI575_Lec07_Eigenvalues.pdf`.
A scan is a **dry run**: it only reads the folder and writes its proposals as JSON. Nothing is renamed
or moved until the user approves the plan in the app.

The organizer fills the file-level fields of the shared handoff format
([`../shared/handoff.schema.json`](../shared/handoff.schema.json)): `class`, `proposed_name`,
`proposed_folder`, `confidence`, `needs_user`, `question` and `summary`. It leaves `items` empty; deadlines
come from the [extractor](../extractor/README.md).

## Run

```bash
cd organizer
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt     # Windows (macOS/Linux: .venv/bin/python)
.venv/Scripts/python -m organizer scan <folder> --out records.json
.venv/Scripts/python -m pytest
```

Options:

| Option | Meaning |
| --- | --- |
| `--mode rules` | Default. Fully offline, no model: no file content leaves the computer. |
| `--mode hybrid-local` | Rules first; files the rules are unsure about (confidence below 0.80) also go to the local model (Qwen through Ollama). Nothing leaves the computer. |
| `--mode hybrid` | Rules first; unsure files go to `claude -p`, so their excerpt leaves the computer. |
| `--mode auto` | Rules first; unsure files go to the local model, and to `claude -p` only when the local answer can't be used. |
| `--class-map map.json` | `{"alias": "CLASS"}` for courses a file names in words, e.g. `{"Coding with AI Agents": "CSCI498"}`. |
| `--out records.json` | Where to write the records (default: stdout). |

A table of what it proposes goes to stderr, one line per file, with `ASK` on files that need the user:

```
0.96  CSCI575  CSCI 575 Course Notes/Lecture7.pdf  ->  CSCI575/LectureNotes/CSCI575_Lec07_Eigenvalues.pdf
0.81  CSCI498  Downloads/syllabus (1).pdf  ->  CSCI498/CSCI498_Syllabus.pdf
0.00  ?        img1099.png  ->  (keep)  ASK
```

## How it works

**1. Read only as much as needed** (`readers.py`). Each file is opened for paged reading: PDFs page by page
with `pypdf`, DOCX (paragraphs and tables) with `python-docx` in chunks of about one printed page, plus
`.txt` and `.md`. The classifier asks for page one first and reads up to three pages only while it is still
unsure. The record's summary says how many pages that took. A title is taken from the PDF's metadata or the
DOCX title / first heading, ignoring placeholders like "untitled". Images and files that cannot be read
(corrupt or password-protected PDFs) get a record with an error instead of crashing the scan.

**2. Decide the course** (`classify.py`). Course codes (2-4 letters + 3 digits, e.g. `CSCI 575`,
`csci575`) earn points by where they appear:

| Where the code appears | Points |
| --- | --- |
| A folder name or the file name | 3.0 |
| The document title | 2.5 |
| The first 5 lines of page one | 2.0 |
| Lines 6-40 of page one | 1.0 |
| Later in the text | 0.5 (repeats add a little) |
| A line saying "Prerequisite", "co-req", "cross-listed" | 0 (it names a different course on purpose) |

Codes that already name a folder somewhere in the scan get a 1.25× boost. Confidence combines how many
points the winner has with how far ahead of the runner-up it is, so two courses with equal evidence give a
low score. Look-alikes such as `Room 340`, `Page 101`, `HW 123` and `img1099` are not taken for course codes.

**3. Decide the kind of document**: syllabus, announcement, study guide, exam, homework, lecture or notes,
from the file name and title first and the first lines of the text only if those say nothing, along with any
lecture, homework or chapter number.

**4. Propose a name and folder** (`propose.py`).

| Kind | Folder | Name |
| --- | --- | --- |
| Syllabus | `CLASS/` | `CLASS_Syllabus.pdf` |
| Lecture | `CLASS/LectureNotes/` | `CLASS_Lec07_Topic.pdf` |
| Homework | `CLASS/Homework/` | `CLASS_HW03_Topic.pdf` |
| Exam | `CLASS/Exams/` | `CLASS_Midterm_Topic.pdf` |
| Study guide | `CLASS/Notes/` | `CLASS_Ch07_StudyGuide.docx` |
| Announcement | `CLASS/Announcements/` | `CLASS_Announcement_Topic.pdf` |
| Other notes | `CLASS/Notes/` | `CLASS_Notes_Topic.docx` |

The topic is up to three words from the title, a meaningful file name, or the first line of text, with
course codes, dates, semesters and the words the kind already says removed. Names like `img1099`,
`Document (3)` or `download` don't count as meaningful. A file already in the right place with the right
name gets `null` for both fields (keep as is). A file already in the right folder but with a messy name gets a
`proposed_name` and `proposed_folder: null`, which means it is renamed where it is and stays in its current folder
(for example `CSCI498/syllabus.txt` becomes `CSCI498/CSCI498_Syllabus.txt`). If two files would get the same target, or the target already
exists, the later one becomes `_2`, `_3`, compared without regard to case as Windows and macOS do.

**5. Ask instead of guessing.** A file with no course found, or a confidence below 0.60, gets
`needs_user: true` and a `question` for the app to show, for example *"'img1099.png' is an image, so I
could only go by its name, which has no course code. Which class is it from?"* A file with no course found
gets no proposed move at all.

**6. Model modes: a second opinion** (`llm.py`). Only for readable files under 0.80 confidence, and only in
`hybrid-local`, `hybrid` or `auto`. Every call goes through the team's shared client,
[`shared/orgllm`](../shared/orgllm), which reaches either the local model (`qwen3.5:4b` through Ollama by
default, `ORGANIZER_LOCAL_MODEL` to change it; start it with `cd shared && python -m orgllm up`) or
`claude -p`. What is sent: the file's path relative to the scanned folder, its title, the course codes
already in the folder, and at most 2,500 characters of page one. With the local model none of it leaves
the computer.

| Tier | Confidence cap |
| --- | --- |
| Local model | 0.75 (a small model is trusted less) |
| Claude | 0.85 |

An answer is accepted only if the course it names already appears in the folder, the class map, or the
file itself. An invented course is dropped with a warning and the user is asked. In `auto`, a file goes on
to Claude only when the local model is not running, fails, gives a course that fails that check, or can't
tell; the reason is recorded in `escalated`. If a model is not there at all (Ollama not running, `claude`
not installed), the scan warns once and keeps the rules' answers; if a call fails (usage limit, timeout),
it warns for that file and keeps the rules' answer. Either way the scan finishes.

## Sandbox: scanning inside Docker

`scan <folder> --sandbox` runs the same scan inside a Docker container that cannot change or send out
the user's files, and returns the same records as a normal scan. It needs Docker Desktop running;
the first run builds the image (`agentic-organizer:sandbox`, about 220 MB, a minute or two).

```bash
.venv/Scripts/python -m organizer scan <folder> --sandbox --out records.json
# or build the image yourself, from the repo root:
docker build -f organizer/Dockerfile -t agentic-organizer:sandbox .
```

The container (`Dockerfile`, started by `sandbox.py`) gets:

| Restriction | Docker flag | Effect |
| --- | --- | --- |
| The folder is mounted read-only at `/data` | `--mount ...,readonly` | no file can be created, edited, renamed or deleted |
| Its own file system is read-only too | `--read-only` (a small `/tmp` is allowed) | the program cannot change itself |
| No network | `--network none` | no file content can leave the machine |
| Not root, no Linux capabilities, no privilege escalation | `USER 10001`, `--cap-drop ALL`, `--security-opt no-new-privileges` | nothing can lift those limits |
| Memory and process limits | `--memory 1g`, `--pids-limit 128` | a bad file cannot exhaust the computer |

Inside the sandbox, each write and network attempt is refused:

```
create /data/new.txt   blocked: Read-only file system
edit a syllabus        blocked: Read-only file system
rename a file          blocked: Read-only file system
delete a file          blocked: Read-only file system
reach the internet     blocked: Network is unreachable
running as uid 10001
```

Only `rules` mode runs in the sandbox, because the model modes need the network to reach Ollama or
`claude -p`. The
class map is passed in as an argument (`--class-map-json`), since the container can read nothing but
`/data`. The executor deliberately runs outside the sandbox, on the host, and only with an approved plan.
`Dockerfile.dockerignore` sends only the organizer package, its runtime requirements and the shared schema
into the build, never a venv or `private/` files.

## Executor: apply and undo

The executor (`executor.py`) is the only code that changes files, and it only makes the moves the user
approved in the app: the `approvedPlan` from the shared schema, `{root, approved_moves: [{id, from, to}]}`,
with paths relative to `root`.

```bash
.venv/Scripts/python -m organizer apply approved-plan.json [--dry-run]
.venv/Scripts/python -m organizer undo <folder> [--log <undo log>]
```

Both print the app's `ApplyResult` as JSON on stdout (`{"ok", "moved", "message"}`, plus `log` and
`problems`) and a readable message on stderr. The exit code is 0 when `ok` is true, 1 otherwise.

How it keeps the folder safe:

1. **Check everything first.** Every move must start at a real file inside the folder and end at a path
   inside the folder that does not exist yet. No `..`, no absolute paths, no writing into `.organizer/`, no
   file moved twice, no two files to one target (compared without regard to case). One bad move rejects
   the whole plan, and nothing changes.
2. **Undo log before the first move.** `<folder>/.organizer/undo-<time>.json` records each move with the
   file's SHA-256 and size, plus every folder the executor creates. The log is rewritten (atomically) after
   each move, so it is accurate even if the program stops halfway.
3. **Never overwrite.** If a target appears after the check, or a move fails (for example a file open in
   another program), the executor stops and undoes the moves it already made in that run.
4. **Undo restores the folder.** Files go back newest first. Each restored file's SHA-256 is compared with
   the log, and folders the executor created are removed if they are empty again. Undo never overwrites a
   file the user put back in the old spot; it reports that file and leaves it where it is. A file edited
   after the move is still restored, with a note that its contents changed.

`--dry-run` checks the plan and lists the moves without making them. The scanner never lists `.organizer/`.

## Output

Schema-valid records (checked on every run; the CLI exits 2 on a schema error) plus an `_organizer` key the
app may ignore:

```json
{
  "id": "f87d63eda",
  "path": "Downloads/syllabus (1).pdf",
  "class": "CSCI498",
  "proposed_name": "CSCI498_Syllabus.pdf",
  "proposed_folder": "CSCI498",
  "confidence": 0.81,
  "needs_user": false,
  "summary": "CSCI498 syllabus (classified from 1 of 1 page).",
  "items": []
}
```

`_organizer` reports the mode, files scanned, pages read out of pages total, how many files ask the user,
and warnings (renamed collisions, model failures, dropped answers). For the models it gives
`local_calls` and `claude_calls` as numbers (the app's privacy panel reads them), `local_files` and
`claude_files` naming the files each one saw, and `escalated` (`{file, reason}`, as in the extractor) for
files `auto` passed on to Claude.

Record ids are `"f" + sha1(relative path)[:8]`, the same formula the extractor uses, so the app can merge
the organizer's and the extractor's record for one file by id.

## Tests

`tests/` builds synthetic stand-ins for the proposal's five examples with `reportlab` and `python-docx` in a
temporary folder; no real user files are used or committed. They check that:

- each example gets the class, folder and name the user confirmed, and the whiteboard photo asks
- the output matches the shared schema and the extractor's ids
- a scan leaves every file byte-for-byte unchanged (SHA-256 before and after)
- reading stops early, prerequisites don't win, ties ask, collisions are numbered, existing files are never targeted
- the model modes ask only about unsure files, accept grounded answers, drop invented ones and survive a
  model failing; `auto` goes to Claude only when the local answer can't be used (with a fake model, so tests
  never call Ollama or Claude)
- apply then undo leaves every file and folder exactly as before (SHA-256 of every file); rejected moves leave
  their files untouched; each kind of bad move rejects the whole plan with nothing changed; a failure halfway
  rolls back; undo reports edited files and never overwrites a new file
- inside the sandbox, seven kinds of writes fail with "Read-only file system", the executor cannot move a
  file, there is no network and the user is not root, and the sandboxed scan returns exactly the host's
  records (these tests skip themselves when Docker is not running)

## Not yet

- **App wiring**: the app's `ORGANIZER_BACKEND=real` slot; its `ORGANIZER_MODES` list needs `hybrid-local`
  and `auto` added.
- **Measurement**: the 5 examples and a 20-file sample labeled by our user (target: at least 80% right).
- Image/OCR reading; the SQLite index.
