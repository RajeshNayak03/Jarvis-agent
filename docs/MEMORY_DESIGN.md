# Memory Design

The model remembers nothing between calls, so the program does it. The code is in `researchai/memory.py`.

| Kind | What it is | Lasts |
|---|---|---|
| Short-term | The messages sent to the model now | One model call |
| Long-term | Every message, saved in SQLite | Until you delete the file |

## Continuing a conversation

The typed version lists the 5 latest conversations at the start, and the web page shows them in the sidebar. Choosing one loads all its messages. New messages are saved after each answer. If saving fails, a warning appears and the next save tries again. Questions that end in a model error are not saved.

The system prompt is not saved, because it contains today's date and may change between versions.

## Fitting the model's context

The model is given 8,192 tokens. 2,800 are kept for the tool list and the reply, which leaves 5,392 for messages. When a conversation is larger:

1. The oldest questions are left out, each together with its tool calls and answer.
2. If the current question alone is too large, its older tool results are replaced by `[removed to save space]`.

The saved conversation is never shortened. Token counts are estimates, checked against real counts for English, Hindi, Telugu and numbers.

## Searching earlier conversations

The `search_memory` tool finds up to 8 messages that share the most words with the query. It matches words, not meaning.

**Limit:** the small model often does not think of using it. Asking directly works better, for example "Search memory for my name."

## Privacy

- Conversations are stored **unencrypted**, including text read from documents.
- The file is `data/memory.db`, which Git ignores.
- After an earlier chat or a document has been read, web searches need approval. This still applies when the conversation is continued later.
