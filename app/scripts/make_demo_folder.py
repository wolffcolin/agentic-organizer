"""Build a messy demo semester folder with synthetic stand-ins for the proposal's five examples.

    cd extractor && .venv/Scripts/python ../app/scripts/make_demo_folder.py      (Windows)
    cd extractor && .venv/bin/python ../app/scripts/make_demo_folder.py          (macOS/Linux)

Writes <repo>/demo-folder (gitignored). Needs reportlab and python-docx, which the extractor's venv has.
Run it again to reset the folder after a demo (e.g. once the executor has moved files). It only replaces a folder
that contains nothing but these demo files, unless you pass --force.

Everything here is made up. Never put real user files in the repo (it is public).
"""
from __future__ import annotations

import argparse
import shutil
import struct
import sys
import zlib
from pathlib import Path

import docx
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "demo-folder"

# ---------------------------------------------------------------- content

LECTURE7 = [
    """Lecture 7: Eigenvalues and Eigenvectors
CSCI 575 Machine Learning, Fall 2026

Definition
A nonzero vector v is an eigenvector of A if A v = lambda v.
lambda is the eigenvalue that belongs to v.

Finding them
Solve det(A - lambda I) = 0 for lambda, then (A - lambda I) v = 0 for v.""",
    """Diagonalization
If A has n independent eigenvectors, A = P D P^-1.
D holds the eigenvalues; the columns of P are the eigenvectors.

Why it matters for ML
PCA keeps the eigenvectors of the covariance matrix with the largest eigenvalues.""",
]

CSCI498_SYLLABUS = [
    """CSCI 498 - Applied Machine Learning
Colorado School of Mines, Fall 2026
Instructor: Dr. Example     Office hours: Tuesdays 2-4 pm

Course description
This course covers supervised learning, model evaluation and deployment.
Study groups are encouraged. Late work loses 10% per day.

Grading
Homework 40%, Midterm 25%, Final exam 30%, participation 5%.""",
    """Schedule
Week | Date | Topic | Due
1 | Aug 24 | Course introduction |
2 | Aug 31 | Linear models | HW 1 due Sep 4
4 | Sep 14 | Regularization | HW 2 due Sep 18
6 | Sep 28 | Trees and ensembles | HW 3 due Oct 2
7 | Oct 5 | Evaluation | HW 4 due Oct 9
8 | Oct 12 | Review | Midterm exam on Wednesday, Oct 14, in class
9 | Oct 26 | Neural networks | HW 5 due Oct 30
11 | Nov 9 | Deployment | HW 6 due Nov 13 by 11:59 pm
12 | Nov 16 | Fairness | HW 7 due Nov 20
14 | Nov 30 | Wrap-up | HW 8 due Dec 4
Finals week | Final exam: Dec 10, 7:00 pm

Please see Canvas for announcements.""",
]

STUDY_GUIDE = [
    "CSCI 498",
    "Posted: Sep 30, 2026",
    "Chapter 7: Model evaluation",
    "- Confusion matrices, precision, recall, F1",
    "- ROC curves and AUC",
    "- Cross-validation vs hold-out",
    "Notes from lecture: the bias-variance tradeoff shows up on every exam.",
    "TODO: study ch. 7 before the midterm",
]

DSCI475_SYLLABUS = [
    """DSCI 475 - Data Science Capstone
Syllabus, Fall 2026

Assignments
HW 3 due Oct 27
HW 4 due Nov 10
HW 5 due Dec 1
Project proposal due Oct 20
Final project presentation: Dec 8"""
]

DSCI475_ANNOUNCEMENT = [
    """DSCI 475 Announcement
Posted: Nov 8, 2026

Due to the server outage, the due date for HW 4 has been moved to Nov 12.
All other deadlines are unchanged."""
]

# Relative path -> what the user confirmed in the proposal (used for the checklist printed at the end).
EXPECTED = {
    "CSCI 575 Course Notes/Lecture7.pdf":
        "Ex 1: CSCI575 -> CSCI575/LectureNotes/CSCI575_Lec07_Eigenvalues.pdf",
    "Downloads/syllabus (1).pdf":
        "Ex 2: CSCI498, filed under CSCI498/; HW 1-8, Midterm Oct 14, Final Dec 10",
    "Notes.docx":
        "Ex 3: CSCI498, filed under CSCI498/Notes/; to-do 'study ch. 7' before the midterm (Oct 13)",
    "img1099.png":
        "Ex 4 (hard): no course in the name -> the app asks which class",
    "DSCI475/DSCI475_Syllabus.pdf":
        "Ex 5 (hard): says HW 4 due Nov 10 ...",
    "Downloads/DSCI475 announcement - HW4 extension.pdf":
        "Ex 5 (hard): ... moved to Nov 12 -> HW 4 on Nov 12 (week of Nov 9), citing both files",
}

# ---------------------------------------------------------------- writers


def make_pdf(path: Path, pages: list[str], title: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=letter)
    if title:
        c.setTitle(title)
    for text in pages:
        y = 740
        for i, line in enumerate(text.splitlines()):
            c.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 14 if i == 0 else 11)
            c.drawString(72, y, line)
            y -= 20 if i == 0 else 15
        c.showPage()
    c.save()


def make_docx(path: Path, heading: str, paragraphs: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    d = docx.Document()
    d.core_properties.title = ""  # like a real "Notes.docx": the title is only in the heading
    d.add_heading(heading, level=1)
    for p in paragraphs:
        d.add_paragraph(p)
    d.save(str(path))


def make_whiteboard_png(path: Path, w: int = 480, h: int = 320) -> None:
    """A light-grey 'whiteboard' with a hand-drawn-looking 2x2 matrix and an arrow. No text, no course code."""
    px = [[(235, 237, 240)] * w for _ in range(h)]

    def rect(x0: int, y0: int, x1: int, y1: int, rgb=(40, 60, 140)) -> None:
        for y in range(max(0, y0), min(h, y1)):
            row = px[y]
            for x in range(max(0, x0), min(w, x1)):
                row[x] = rgb

    rect(80, 80, 86, 240)    # left bracket
    rect(80, 80, 104, 86)
    rect(80, 234, 104, 240)
    rect(234, 80, 240, 240)  # right bracket
    rect(216, 80, 240, 86)
    rect(216, 234, 240, 240)
    for cx, cy in ((125, 120), (195, 120), (125, 195), (195, 195)):  # matrix entries as blobs
        rect(cx - 9, cy - 12, cx + 9, cy + 12, (30, 30, 30))
    rect(270, 157, 360, 163, (170, 40, 40))  # arrow shaft
    for i in range(14):                      # arrow head
        rect(346 + i, 146 + i, 348 + i, 174 - i, (170, 40, 40))
    rect(380, 110, 386, 210, (30, 30, 30))   # a lambda-ish stroke
    rect(386, 150, 420, 156, (30, 30, 30))

    raw = b"".join(b"\x00" + bytes(c for p in row for c in p) for row in px)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    path.write_bytes(png)


# ---------------------------------------------------------------- main


def build(out: Path) -> None:
    make_pdf(out / "CSCI 575 Course Notes" / "Lecture7.pdf", LECTURE7, title="Eigenvalues")
    make_pdf(out / "Downloads" / "syllabus (1).pdf", CSCI498_SYLLABUS)
    make_docx(out / "Notes.docx", "Chapter 7 Study Guide", STUDY_GUIDE)
    make_whiteboard_png(out / "img1099.png")
    make_pdf(out / "DSCI475" / "DSCI475_Syllabus.pdf", DSCI475_SYLLABUS)
    make_pdf(out / "Downloads" / "DSCI475 announcement - HW4 extension.pdf", DSCI475_ANNOUNCEMENT)


def safe_to_replace(out: Path) -> bool:
    """True if `out` holds only files this script makes (in their original or moved places)."""
    names = {Path(p).name for p in EXPECTED} | {"CSCI575_Lec07_Eigenvalues.pdf"}
    return all(f.is_dir() or f.name in names or f.suffix in {".pdf", ".docx", ".png"} and f.stem.startswith(
        ("CSCI575_", "CSCI498_", "DSCI475_")) for f in out.rglob("*"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", nargs="?", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--force", action="store_true", help="replace the folder even if it holds other files")
    args = ap.parse_args(argv)
    out: Path = args.out.resolve()

    if out.exists():
        if not args.force and not safe_to_replace(out):
            print(f"{out} has files this script didn't make; not touching it (use --force).", file=sys.stderr)
            return 1
        shutil.rmtree(out)
    build(out)

    print(f"Demo folder: {out}\n")
    for rel, what in EXPECTED.items():
        print(f"  {rel}\n      {what}")
    print("\nIn the app: Pick folder -> this folder -> Scan (ORGANIZER_BACKEND=real or extractor).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
