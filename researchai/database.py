"""One safe way to open our SQLite files."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    # A new connection each time, because tools run in their own thread.
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        with db:  # saves everything, or nothing if an error happens
            yield db
    finally:
        db.close()
