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
| `--mode rules` | Default. Fully offline: no file content leaves the computer. |
| `--mode hybrid` | Rules first; files the rules are unsure about (confidence below 0.80) also go to `claude -p`. |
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
name gets `null` for both fields (keep as is). If two files would get the same target, or the target already
exists, the later one becomes `_2`, `_3`, compared without regard to case as Windows and macOS do.

**5. Ask instead of guessing.** A file with no course found, or a confidence below 0.60, gets
`needs_user: true` and a `question` for the app to show, for example *"'img1099.png' is an image, so I
could only go by its name, which has no course code. Which class is it from?"* A file with no course found
gets no proposed move at all.

**6. Hybrid mode: a second opinion from Claude** (`llm.py`). Only for readable files under 0.80 confidence.
What is sent: the file's path relative to the scanned folder, its title, the course codes already in the
folder, and at most 2,500 characters of page one. Claude's answer is capped at 0.85 confidence and is
accepted only if the course it names already appears in the folder, the class map, or the file itself. An
invented course is dropped with a warning and the user is asked. If `claude -p` fails (not installed, usage
limit), the rules' answer stands and the scan finishes.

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

`_organizer` reports the mode, files scanned, pages read out of pages total, Claude calls, how many files
ask the user, and warnings (renamed collisions, Claude failures, dropped answers).

Record ids are `"f" + sha1(relative path)[:8]`, the same formula the extractor uses, so the app can merge
the organizer's and the extractor's record for one file by id.

## Tests

`tests/` builds synthetic stand-ins for the proposal's five examples with `reportlab` and `python-docx` in a
temporary folder; no real user files are used or committed. They check that:

- each example gets the class, folder and name the user confirmed, and the whiteboard photo asks
- the output matches the shared schema and the extractor's ids
- a scan leaves every file byte-for-byte unchanged (SHA-256 before and after)
- reading stops early, prerequisites don't win, ties ask, collisions are numbered, existing files are never targeted
- hybrid mode asks Claude only about unsure files, accepts grounded answers, drops invented ones and survives Claude failing (with a fake Claude, so tests never use the real one)

## Not yet

- **Executor and undo**: applying the app's `approvedPlan`, an undo log with SHA-256 hashes, and an undo
  that restores the folder and checks those hashes.
- **Docker sandbox**: running the scan with the folder mounted read-only, with a test that a write fails.
- **App wiring**: the app's `ORGANIZER_BACKEND=real` slot.
- **Measurement**: the 5 examples and a 20-file sample labeled by our user (target: at least 80% right).
- Local model (Qwen) for private steps; image/OCR reading; the SQLite index.
