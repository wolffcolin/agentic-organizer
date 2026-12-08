"""Readers: paged reading of PDF/DOCX/text, titles, and graceful failure. All files are synthetic."""
from pathlib import Path

import docx
from reportlab.pdfgen import canvas

from organizer.readers import PAGE_CHARS, list_files, open_file


def make_pdf(path: Path, pages: list[str], title: str | None = None) -> Path:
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
    d = docx.Document()
    d.core_properties.title = core_title
    if heading:
        d.add_heading(heading, level=1)
    for p in paragraphs:
        d.add_paragraph(p)
    d.save(str(path))
    return path


def test_pdf_reads_one_page_at_a_time(tmp_path):
    pdf = make_pdf(tmp_path / "Lecture7.pdf", ["CSCI 575 Lecture 7", "Eigenvalues continued"], title="Eigenvalues")
    f = open_file(pdf)
    assert f.kind == "pdf" and f.error is None
    assert f.page_count == 2
    assert f.title == "Eigenvalues"
    assert "CSCI 575" in f.page(0)
    assert f.pages_read == 1, "only the first page should have been read so far"
    assert "Eigenvalues continued" in f.text()
    assert f.pages_read == 2


def test_docx_title_from_heading(tmp_path):
    p = make_docx(tmp_path / "Notes.docx", "Chapter 7 Study Guide", ["TODO: study ch. 7 before the midterm"])
    f = open_file(p)
    assert f.kind == "docx" and f.error is None
    assert f.title == "Chapter 7 Study Guide"
    assert "study ch. 7" in f.page(0)


def test_docx_core_title_wins(tmp_path):
    p = make_docx(tmp_path / "x.docx", "Some heading", ["body"], core_title="DSCI 475 Homework 4")
    assert open_file(p).title == "DSCI 475 Homework 4"


def test_long_text_is_split_into_pages(tmp_path):
    p = tmp_path / "long.txt"
    p.write_text("\n".join(f"line {i} " + "x" * 90 for i in range(200)), encoding="utf-8")
    f = open_file(p)
    assert f.page_count > 1
    assert all(len(f.page(i)) <= PAGE_CHARS + 200 for i in range(f.page_count))
    assert f.page(f.page_count) == ""  # past the end


def test_bad_files_do_not_raise(tmp_path):
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not really a pdf")
    img = tmp_path / "img1099.png"
    img.write_bytes(b"\x89PNG\r\n")
    for p, kind in [(broken, "pdf"), (img, "image")]:
        f = open_file(p)
        assert f.kind == kind
        assert f.error
        assert f.page(0) == "" and f.text() == ""


def test_list_files_skips_hidden_and_tool_folders(tmp_path):
    (tmp_path / "CSCI575").mkdir()
    (tmp_path / "CSCI575" / "a.pdf").write_bytes(b"x")
    (tmp_path / "img1099.png").write_bytes(b"x")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("x")
    (tmp_path / ".organizer").mkdir()
    (tmp_path / ".organizer" / "undo.json").write_text("{}")
    (tmp_path / ".DS_Store").write_text("x")
    names = [p.relative_to(tmp_path).as_posix() for p in list_files(tmp_path)]
    assert names == ["CSCI575/a.pdf", "img1099.png"]
