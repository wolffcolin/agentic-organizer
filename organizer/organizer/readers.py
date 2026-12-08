"""File readers for the organizer.

The classifier reads a file one page at a time and stops as soon as it knows the class
(proposal, section 3 step 2: "reading further into a file only when the first page isn't
enough"). So a reader opens a file cheaply and hands out pages on demand instead of
extracting the whole document up front.

Supported: PDF and DOCX (the proposal's scope), plus plain text and Markdown.
Images and everything else are listed but not read; the classifier decides from the
file name alone or asks the user (proposal example 4).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

READABLE = {".pdf", ".docx", ".txt", ".md"}
IMAGES = {".png", ".jpg", ".jpeg", ".heic", ".gif", ".bmp", ".tif", ".tiff", ".webp"}

# DOCX and text files have no real pages, so they are split into chunks of about this many
# characters, roughly one printed page.
PAGE_CHARS = 3000

# Folders a scan never descends into.
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".organizer"}


def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext == ".docx":
        return "docx"
    if ext in {".txt", ".md"}:
        return "text"
    if ext in IMAGES:
        return "image"
    return "other"


@dataclass
class OpenedFile:
    """One file, opened for paged reading. `error` is set instead of raising when it can't be read."""

    path: Path
    kind: str
    title: str | None = None
    page_count: int = 0
    error: str | None = None
    _pdf: object = field(default=None, repr=False)
    _chunks: list[str] = field(default_factory=list, repr=False)
    pages_read: int = 0

    def page(self, i: int) -> str:
        """Text of page i (0-based), or "" past the end or for unreadable files."""
        if self.error or i < 0 or i >= self.page_count:
            return ""
        self.pages_read = max(self.pages_read, i + 1)
        if self._pdf is not None:
            try:
                return self._pdf.pages[i].extract_text() or ""
            except Exception:  # a single bad page should not sink the file
                return ""
        return self._chunks[i]

    def text(self, upto: int | None = None) -> str:
        """Text of the first `upto` pages (all pages when None)."""
        n = self.page_count if upto is None else min(upto, self.page_count)
        return "\n".join(self.page(i) for i in range(n))


def open_file(path: Path) -> OpenedFile:
    path = Path(path)
    f = OpenedFile(path=path, kind=kind_of(path))
    try:
        if f.kind == "pdf":
            _open_pdf(f)
        elif f.kind == "docx":
            _open_docx(f)
        elif f.kind == "text":
            _set_chunks(f, path.read_text(encoding="utf-8", errors="replace"))
        else:
            f.error = f"not readable ({f.kind})"
    except Exception as e:
        f.error = f"could not read {f.kind}: {type(e).__name__}: {e}"
        f.page_count = 0
    return f


def _open_pdf(f: OpenedFile) -> None:
    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    reader = PdfReader(str(f.path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")  # many "protected" PDFs open with an empty password
        except Exception:
            pass
        if reader.is_encrypted and not _can_read(reader):
            raise ValueError("PDF is password protected")
    f._pdf = reader
    f.page_count = len(reader.pages)
    meta = reader.metadata
    f.title = clean_title(meta.title if meta else None)


# Titles that tools stamp on a document by default and that say nothing about it.
PLACEHOLDER_TITLES = {"untitled", "untitled document", "document", "presentation", "slide 1", "title", "none"}


def clean_title(title) -> str | None:
    if not isinstance(title, str):
        return None
    t = title.strip()
    for prefix in ("Microsoft Word - ", "Microsoft PowerPoint - "):
        if t.startswith(prefix):
            t = t[len(prefix):].rsplit(".", 1)[0].strip()
    return None if not t or t.lower() in PLACEHOLDER_TITLES else t


def _can_read(reader) -> bool:
    try:
        _ = reader.pages[0].extract_text()
        return True
    except Exception:
        return False


def _open_docx(f: OpenedFile) -> None:
    import docx

    d = docx.Document(str(f.path))
    lines = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            lines.append(" | ".join(c.text.strip() for c in row.cells))
    title = (d.core_properties.title or "").strip()
    if not title:
        # The first heading or Title-styled paragraph is the title a person sees.
        for p in d.paragraphs:
            style = (p.style.name if p.style is not None else "") or ""
            if p.text.strip() and (style == "Title" or style.startswith("Heading")):
                title = p.text.strip()
                break
    f.title = clean_title(title)
    _set_chunks(f, "\n".join(lines))


def _set_chunks(f: OpenedFile, text: str) -> None:
    """Split text into page-sized chunks on line boundaries."""
    chunks, cur, size = [], [], 0
    for line in text.splitlines():
        if size + len(line) > PAGE_CHARS and cur:
            chunks.append("\n".join(cur))
            cur, size = [], 0
        cur.append(line)
        size += len(line) + 1
    if cur or not chunks:
        chunks.append("\n".join(cur))
    f._chunks = chunks
    f.page_count = len(chunks)


def list_files(root: Path) -> list[Path]:
    """Every file under root (all kinds, so images and stray files get a record too), sorted.
    Hidden files and tool folders are skipped."""
    root = Path(root)
    out = []
    for p in root.rglob("*"):
        rel = p.relative_to(root).parts
        if any(part in SKIP_DIRS or part.startswith(".") for part in rel):
            continue
        if p.is_file():
            out.append(p)
    # One order on every OS (Windows paths compare ignoring case, Linux paths don't), so the same
    # folder always gets the same proposals, including which of two colliding files becomes _2.
    def key(p: Path) -> tuple[str, str]:
        rel = p.relative_to(root).as_posix()
        return rel.casefold(), rel
    return sorted(out, key=key)
