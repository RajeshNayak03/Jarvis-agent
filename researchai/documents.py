"""Turns PDF, DOCX and TXT files into plain text."""

import zipfile
from pathlib import Path

import docx
import pypdf
from docx.table import Table

SUPPORTED_TYPES = {".pdf", ".docx", ".txt"}
MAX_FILE_BYTES = 10_000_000
MAX_UNZIPPED_BYTES = 100_000_000  # a DOCX is a zip file, and a tiny one can unpack to gigabytes


class DocumentError(Exception):
    """The document cannot be read. The message is safe to show to the user."""


def extract_text(path: Path) -> str:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise DocumentError(f"'{path.name}' is larger than {MAX_FILE_BYTES // 1_000_000} MB.")
    readers = {".pdf": _read_pdf, ".docx": _read_docx, ".txt": _read_txt}
    try:
        text = readers[path.suffix.lower()](path)
    except DocumentError:
        raise
    except Exception as error:  # damaged files make the libraries fail in many different ways
        raise DocumentError(f"'{path.name}' is damaged or password-protected.") from error
    if not text.strip():
        raise DocumentError(f"'{path.name}' has no readable text. It may be empty or a scanned image.")
    return text


def _read_pdf(path: Path) -> str:
    pages = [page.extract_text() for page in pypdf.PdfReader(path).pages]
    return "\n\n".join(f"[page {n}]\n{text}" for n, text in enumerate(pages, 1) if text.strip())


def _read_docx(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_UNZIPPED_BYTES:
            raise DocumentError(f"'{path.name}' is too large when unpacked.")
    lines = []
    for block in docx.Document(str(path)).iter_inner_content():
        if isinstance(block, Table):
            lines += [" | ".join(cell.text for cell in row.cells) for row in block.rows]
        else:
            lines.append(block.text)
    return "\n".join(lines)


def _read_txt(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):  # Notepad and PowerShell sometimes save UTF-16
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")
