"""Memory: saves conversations in SQLite, and chooses what fits in the model's context."""

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

Message = dict[str, Any]

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    extra TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_by_conversation ON messages(conversation_id);
"""


class ConversationStore:
    """Long-term memory. Everything is kept, in plain text, in one file on this computer."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # A new connection each time, because tools run in their own thread.
        db = sqlite3.connect(self.path)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            with db:  # saves everything, or nothing if an error happens
                yield db
        finally:
            db.close()

    def save(self, conversation_id: int | None, messages: list[Message]) -> int:
        """Add messages to a conversation, starting a new one if the id is None."""
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with self._connect() as db:
            if conversation_id is None:
                title = " ".join(messages[0]["content"].split())[:60]
                conversation_id = db.execute(
                    "INSERT INTO conversations (title, updated_at) VALUES (?, ?)", (title, now)
                ).lastrowid
            else:
                db.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id)
                )
            for message in messages:
                # "extra" holds what only some messages have, such as tool_calls
                extra = {k: v for k, v in message.items() if k not in ("role", "content")}
                db.execute(
                    "INSERT INTO messages (conversation_id, role, content, extra, created_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (conversation_id, message["role"], message["content"], json.dumps(extra), now),
                )
        return conversation_id

    def load(self, conversation_id: int) -> list[Message]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT role, content, extra FROM messages WHERE conversation_id = ? ORDER BY id",
                (conversation_id,),
            ).fetchall()
        return [{"role": role, "content": content, **json.loads(extra)} for role, content, extra in rows]

    def recent(self, limit: int = 5) -> list[tuple[int, str, str]]:
        """The latest conversations as (id, title, time)."""
        with self._connect() as db:
            return db.execute(
                "SELECT id, title, updated_at FROM conversations ORDER BY updated_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()

    def search(self, query: str, limit: int = 8) -> list[tuple[str, str, str]]:
        """Messages sharing the most words with the query, as (role, text, time)."""
        # shortcut: matches words, not meaning, in the last 5000 messages; Phase 6 adds embeddings
        words = {word for word in re.findall(r"\w+", query.casefold()) if len(word) > 2}
        with self._connect() as db:
            rows = db.execute(
                "SELECT role, content, created_at FROM messages"
                " WHERE role IN ('user', 'assistant') AND content != '' ORDER BY id DESC LIMIT 5000"
            ).fetchall()
        scored = [(sum(word in row[1].casefold() for word in words), row) for row in rows]
        matches = sorted((item for item in scored if item[0]), key=lambda item: -item[0])
        return [row for _, row in matches[:limit]]


def estimate_tokens(message: Message) -> int:
    """A cautious guess, checked against real counts from qwen2.5."""
    text = json.dumps(message, ensure_ascii=False)
    words = sum(c.isascii() and (c.isalpha() or c == " ") for c in text)
    ascii_total = sum(c.isascii() for c in text)
    other_bytes = len(text.encode()) - ascii_total
    # English has 3 or more letters per token, digits and symbols about 1, other scripts 1.5 bytes
    return round(words / 3 + (ascii_total - words) + other_bytes / 1.5)


def fit_context(messages: list[Message], max_tokens: int) -> list[Message]:
    """Short-term memory: the system prompt plus the newest messages that fit.

    Whole old questions are dropped first. If the current question alone is too big, its older
    tool results are emptied. The full history is not changed.
    """
    system, rest = messages[:1], messages[1:]

    def too_big() -> bool:
        return sum(map(estimate_tokens, system + rest)) > max_tokens

    while too_big():
        next_question = next((i for i, m in enumerate(rest) if i and m["role"] == "user"), None)
        if next_question is None:
            break
        rest = rest[next_question:]

    tool_results = [i for i, m in enumerate(rest) if m["role"] == "tool"]
    for i in tool_results[:-1]:
        if not too_big():
            break
        rest[i] = {**rest[i], "content": "[removed to save space]"}
    return system + rest
