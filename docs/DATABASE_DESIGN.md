# Database Design

Three SQLite files, created automatically in `data`.

| File | Holds | Code |
|---|---|---|
| `memory.db` | Conversations | `researchai/memory.py` |
| `documents.db` | Document passages and their embeddings. Can be deleted, because it is rebuilt from the files | `researchai/rag.py` |
| `reminders.db` | Reminders and timers | `researchai/reminders.py` |

## memory.db

```mermaid
erDiagram
    conversations ||--o{ messages : contains
```

**conversations**

| Column | Meaning |
|---|---|
| `id` | Number of the conversation |
| `title` | First 60 characters of the first question |
| `updated_at` | Time of the last save (UTC) |

**messages**

| Column | Meaning |
|---|---|
| `id` | Number of the message, which also gives the order |
| `conversation_id` | The conversation it belongs to |
| `role` | `user`, `assistant` or `tool` |
| `content` | The text |
| `extra` | JSON for fields only some messages have: `tool_calls`, `tool_name` |
| `created_at` | Time it was saved (UTC) |

## documents.db

**documents:** `id`, `name`, `version` (file size, change time and embedding model, to notice changes), `digest` (a fingerprint of the text, to find copies).

**chunks:** `id`, `document_id`, `page` (only for PDFs), `text`, `embedding`. Deleting a document also deletes its chunks.

## reminders.db

**reminders:** `id`, `text`, `due` (local time).

## Rules

- **All or nothing:** the messages of one save are stored together. If one fails, none are stored.
- **Safe values:** text is passed separately from the SQL, so a message cannot run as a database command.
- **Threads:** each operation opens its own connection, because tools run in separate threads.
