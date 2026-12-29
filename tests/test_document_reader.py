import zipfile

import docx
import pypdf
import pytest

from researchai import documents
from researchai.tools.document_reader import PART_CHARACTERS, document_reader_tool
from researchai.tools.registry import ToolError, ToolRegistry


def make_pdf(path, *pages):
    """Write a small real PDF with one line of text on each page."""
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
    ]
    for i, text in enumerate(pages):
        content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objects += [
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R /Resources "
            "<< /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        ]
    data, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n{body}\nendobj\n"
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    size = len(objects) + 1
    path.write_bytes(
        f"{data}xref\n0 {size}\n0000000000 65535 f \n{table}"
        f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{len(data)}\n%%EOF".encode("latin-1")
    )


@pytest.fixture
def uploads(tmp_path):
    folder = tmp_path / "uploads"
    folder.mkdir()
    (tmp_path / "secret.txt").write_text("DUMMY-SECRET")  # outside the uploads folder
    return folder


def read(uploads, filename, only=(), **more):
    registry = ToolRegistry(document_reader_tool(uploads, only))
    tool, args = registry.prepare("read_document", {"filename": filename, **more})
    return tool.run(args)


def test_pdf_with_page_numbers(uploads):
    make_pdf(uploads / "policy.pdf", "Refunds take 14 days.", "Shipping is free.")
    result = read(uploads, "policy.pdf")
    assert "[page 1]\nRefunds take 14 days." in result.text
    assert "[page 2]\nShipping is free." in result.text
    assert result.sources == ["policy.pdf (part 1 of 1)"]


def test_only_chosen_documents_can_be_read(uploads):
    (uploads / "a.txt").write_text("first")
    (uploads / "b.txt").write_text("second")
    assert "first" in read(uploads, "a.txt", only=["a.txt"]).text
    with pytest.raises(ToolError, match=r"Available documents: a\.txt\."):
        read(uploads, "b.txt", only=["a.txt"])


def test_docx_with_table_in_order(uploads):
    document = docx.Document()
    document.add_paragraph("Prices")
    row = document.add_table(rows=1, cols=2).rows[0]
    row.cells[0].text, row.cells[1].text = "Pen", "10"
    document.add_paragraph("End")
    document.save(str(uploads / "prices.docx"))
    assert read(uploads, "prices.docx").text.endswith("Prices\nPen | 10\nEnd")


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_txt_encodings(uploads, encoding):
    (uploads / "a.txt").write_text("Café costs £5", encoding=encoding)
    assert "Café costs £5" in read(uploads, "A.TXT").text


def test_long_document_is_read_in_parts(uploads):
    (uploads / "long.txt").write_text("a" * PART_CHARACTERS + "END")
    assert "END" not in read(uploads, "long.txt").text
    assert read(uploads, "long.txt", part=2).text == "long.txt (part 2 of 2)\nEND"
    assert read(uploads, "long.txt", part=None).sources == ["long.txt (part 1 of 2)"]
    assert read(uploads, "long.txt", part=9).sources == ["long.txt (part 2 of 2)"]


@pytest.mark.parametrize(
    "name", ["../secret.txt", "..\\secret.txt", "missing.txt", "run.exe", ".env", "notes.txt:hidden"]
)
def test_anything_outside_the_list_is_refused(uploads, name):
    (uploads / "notes.txt").write_text("hello")
    (uploads / "run.exe").write_text("not a document")
    with pytest.raises(ToolError, match=r"Available documents: notes\.txt\."):
        read(uploads, name)


def test_absolute_path_is_refused(uploads):
    with pytest.raises(ToolError, match="Available documents: none"):
        read(uploads, str(uploads.parent / "secret.txt"))


def test_unreadable_files_are_explained(uploads):
    writer = pypdf.PdfWriter()
    writer.add_blank_page(100, 100)
    writer.write(uploads / "scanned.pdf")
    writer.encrypt("password", algorithm="RC4-128")
    writer.write(uploads / "locked.pdf")
    (uploads / "broken.pdf").write_bytes(b"not a pdf")
    (uploads / "broken.docx").write_bytes(b"not a docx")
    (uploads / "empty.txt").write_text("  ")
    for name in ("scanned.pdf", "empty.txt"):
        with pytest.raises(ToolError, match="no readable text"):
            read(uploads, name)
    for name in ("locked.pdf", "broken.pdf", "broken.docx"):
        with pytest.raises(ToolError, match="damaged or password-protected"):
            read(uploads, name)


def test_size_limits(uploads, monkeypatch):
    monkeypatch.setattr(documents, "MAX_FILE_BYTES", 1000)
    monkeypatch.setattr(documents, "MAX_UNZIPPED_BYTES", 5000)
    (uploads / "big.txt").write_text("a" * 1001)
    with zipfile.ZipFile(uploads / "bomb.docx", "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "a" * 5001)
    with pytest.raises(ToolError, match="larger than"):
        read(uploads, "big.txt")
    with pytest.raises(ToolError, match="too large when unpacked"):
        read(uploads, "bomb.docx")
