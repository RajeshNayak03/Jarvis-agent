"""RAG: prepares documents once, then finds the passages closest in meaning to a question."""

import hashlib
import math
import re
from array import array
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from researchai.database import connect
from researchai.documents import DocumentError, extract_pages, list_documents
from researchai.llm import EMBED_MODEL

CHUNK_CHARACTERS = 800
OVERLAP_CHARACTERS = 150  # repeated between chunks, so a sentence on the border is not lost
BATCH_SIZE = 32
MAX_PASSAGES = 4
MIN_SCORE = 0.55  # measured with nomic-embed-text: relevant 0.60 or more, unrelated 0.51 or less

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    version TEXT NOT NULL,
    digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page INTEGER,
    text TEXT NOT NULL,
    embedding BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS chunks_by_document ON chunks(document_id);
"""


@dataclass(frozen=True)
class Passage:
    document: str
    page: int | None  # only PDFs have page numbers
    text: str
    score: float

    @property
    def label(self) -> str:
        return f"{self.document}, page {self.page}" if self.page else self.document


def clean(text: str) -> str:
    text = re.sub(r"-\n(?=[a-z])", "", text)  # joins words split across lines: docu-\nment
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def split_text(text: str) -> list[str]:
    """Cut text into overlapping chunks, at a paragraph, line, sentence or word end if possible."""
    chunks, start = [], 0
    while start < len(text):
        end = min(start + CHUNK_CHARACTERS, len(text))
        if end < len(text):
            for separator in ("\n\n", "\n", ". ", " "):
                position = text.rfind(separator, start + CHUNK_CHARACTERS // 2, end)
                if position != -1:
                    end = position + len(separator)
                    break
        chunks.append(text[start:end].strip())
        if end == len(text):
            break
        start = end - OVERLAP_CHARACTERS
        next_word = text.find(" ", start, end - 1)
        if next_word != -1:
            start = next_word + 1
    return [chunk for chunk in chunks if chunk]


class DocumentIndex:
    """Stores each chunk with its embedding. The file can be deleted: it is rebuilt from uploads."""

    def __init__(self, path: Path, embed: Callable[..., list[list[float]]]) -> None:
        self.path = path
        self._embed = embed
        self._skipped: set[tuple[str, str]] = set()  # problem files we already told the user about
        path.parent.mkdir(parents=True, exist_ok=True)
        with connect(path) as db:
            db.executescript(SCHEMA)

    def sync(self, folder: Path, on_status: Callable[[str], None] = lambda text: None) -> None:
        """Make the index match the folder. Unchanged files are skipped, so this is cheap to repeat."""
        files = list_documents(folder)
        with connect(self.path) as db:
            stored = dict(db.execute("SELECT name, version FROM documents"))
            for name in stored.keys() - files.keys():
                self._remove(db, name)
                on_status(f"[documents] {name} was removed")

        for name, path in files.items():
            try:
                info = path.stat()
                version = f"{info.st_size}-{info.st_mtime_ns}-{EMBED_MODEL}"
                if stored.get(name) == version or (name, version) in self._skipped:
                    continue
                pages = [(page, clean(text)) for page, text in extract_pages(path)]
                self._add(name, version, pages, on_status)
            except (DocumentError, OSError) as error:
                with connect(self.path) as db:
                    self._remove(db, name)  # an old version must not answer for a broken file
                self._skipped.add((name, version))
                on_status(f"[documents] Skipped {name}: {error}")

    def _remove(self, db, name: str) -> None:
        if db.execute("DELETE FROM documents WHERE name = ?", (name,)).rowcount:
            self._skipped.clear()  # a skipped copy of this document may be needed now

    def _add(self, name: str, version: str, pages: list, on_status: Callable[[str], None]) -> None:
        digest = hashlib.sha256("\n".join(text for _, text in pages).encode()).hexdigest()
        with connect(self.path) as db:
            copy = db.execute(
                "SELECT name FROM documents WHERE digest = ? AND name != ?", (digest, name)
            ).fetchone()
        if copy:
            raise DocumentError(f"it has the same text as {copy[0]}")

        chunks = [(page, chunk) for page, text in pages for chunk in split_text(text)]
        embeddings: list[list[float]] = []
        for start in range(0, len(chunks), BATCH_SIZE):
            on_status(f"[documents] Preparing {name}: {start} of {len(chunks)} chunks")
            embeddings += self._embed([text for _, text in chunks[start : start + BATCH_SIZE]])

        with connect(self.path) as db:
            self._remove(db, name)
            number = db.execute(
                "INSERT INTO documents (name, version, digest) VALUES (?, ?, ?)", (name, version, digest)
            ).lastrowid
            db.executemany(
                "INSERT INTO chunks (document_id, page, text, embedding) VALUES (?, ?, ?, ?)",
                [
                    (number, page, text, array("f", embedding).tobytes())
                    for (page, text), embedding in zip(chunks, embeddings, strict=True)
                ],
            )
        on_status(f"[documents] {name} is ready")

    def names(self) -> list[str]:
        with connect(self.path) as db:
            return [name for (name,) in db.execute("SELECT name FROM documents ORDER BY name")]

    def search(self, question: str) -> list[Passage]:
        """The passages closest in meaning, best first. Empty when nothing is close enough."""
        [target] = self._embed([question], query=True)
        with connect(self.path) as db:
            rows = db.execute(
                "SELECT name, page, text, embedding FROM chunks JOIN documents"
                " ON documents.id = document_id"
            ).fetchall()
        # shortcut: compares with every chunk; use a vector database above about 100,000 chunks
        passages = [
            # The vectors have length 1, so this sum is their cosine similarity.
            Passage(name, page, text, math.sumprod(target, array("f", embedding)))
            for name, page, text, embedding in rows
        ]
        passages = [passage for passage in passages if passage.score >= MIN_SCORE]
        return sorted(passages, key=lambda passage: -passage.score)[:MAX_PASSAGES]
