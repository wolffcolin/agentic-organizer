"""Synthetic stand-ins for the proposal's five examples. No real user files, ever."""
from pathlib import Path

import docx
import pytest
from reportlab.pdfgen import canvas


def make_pdf(path: Path, pages: list[str], title: str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path))
    if title:
        c.setTitle(title)
    for text in pages:
        y = 800
        for line in text.splitlines():
            c.drawString(72, y, line)
            y -= 14
        c.showPage()
    c.save()
    return path


def make_docx(path: Path, heading: str | None, paragraphs: list[str], core_title: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    d = docx.Document()
    d.core_properties.title = core_title
    if heading:
        d.add_heading(heading, level=1)
    for p in paragraphs:
        d.add_paragraph(p)
    d.save(str(path))
    return path


# path -> (class, proposed path after the move, or None to stay, needs_user)
EXPECTED = {
    "CSCI 575 Course Notes/Lecture7.pdf": ("CSCI575", "CSCI575/LectureNotes/CSCI575_Lec07_Eigenvalues.pdf", False),
    "Downloads/syllabus (1).pdf": ("CSCI498", "CSCI498/CSCI498_Syllabus.pdf", False),
    "Notes.docx": ("CSCI498", "CSCI498/Notes/CSCI498_Ch07_StudyGuide.docx", False),
    "img1099.png": (None, None, True),
    "Downloads/DSCI475 announcement - HW4 extension.pdf":
        ("DSCI475", "DSCI475/Announcements/DSCI475_Announcement_HW4_Extension.pdf", False),
    "DSCI475/DSCI475_Syllabus.pdf": ("DSCI475", None, False),
}


@pytest.fixture
def five_examples(tmp_path) -> Path:
    root = tmp_path / "semester"
    make_pdf(root / "CSCI 575 Course Notes" / "Lecture7.pdf",
             ["Lecture 7: Eigenvalues and Eigenvectors\nCSCI 575 Machine Learning, Fall 2026\nAv = lambda v",
              "Diagonalization"], title="Eigenvalues")
    make_pdf(root / "Downloads" / "syllabus (1).pdf",
             ["CSCI 498 Coding with AI Agents\nSyllabus, Fall 2026\nPrerequisite: CSCI 261\n"
              "HW 1 due Sep 4\nMidterm Oct 14\nFinal exam Dec 10"])
    make_docx(root / "Notes.docx", "Chapter 7 Study Guide",
              ["CSCI 498", "TODO: study ch. 7 before the midterm", "Key ideas: agents, tools, evals"])
    (root / "img1099.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    make_pdf(root / "Downloads" / "DSCI475 announcement - HW4 extension.pdf",
             ["DSCI 475 Announcement\nPosted: Nov 8, 2026\nHW 4 is now due Nov 12 instead of Nov 10."])
    make_pdf(root / "DSCI475" / "DSCI475_Syllabus.pdf",
             ["DSCI 475 Syllabus\nFall 2026\nHW 4 due Nov 10"])
    return root
