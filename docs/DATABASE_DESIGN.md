# Database Design

One SQLite file, `data/memory.db`, created automatically. The code is in `researchai/memory.py`.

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

- **All or nothing:** the messages of one save are stored together. If one fails, none are stored.
- **Safe values:** text is passed separately from the SQL, so a message cannot run as a database command.
- **Threads:** each operation opens its own connection, because tools run in separate threads.
