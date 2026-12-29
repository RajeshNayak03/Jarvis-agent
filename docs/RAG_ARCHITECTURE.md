# RAG Architecture

RAG finds passages in your documents and gives them to the model with the question. The code is in `researchai/rag.py`.

## Preparing documents

This runs at the start and before each question. Only new or changed files in `data/uploads` are processed.

1. **Extract** the text. PDFs keep their page numbers.
2. **Clean** it: join words split across lines, and remove extra spaces.
3. **Split** it into chunks of up to 800 characters, overlapping by about 150.
4. **Embed** each chunk with `nomic-embed-text`: 768 numbers that represent its meaning.
5. **Store** the chunks and embeddings in `data/documents.db`.

Deleted files are removed from the index. A file with the same text as another is skipped, and the web page refuses it. The database can be deleted at any time, because it is rebuilt from the files.

## Answering

1. Python embeds the question and compares it with every chunk.
2. It keeps up to 4 passages scoring 0.55 or more.
3. If there are any, they are added to the conversation through the `search_documents` tool, so the policy and audit log still apply.
4. The model answers, and Python lists the documents and pages it was given.

If nothing matches, no passages are added. The model can still search by itself, and is then told that the documents do not contain the answer.

On the web page you can choose documents. Searching and reading are then limited to those.

## Decisions

**Why Python searches first.** In a live test, the model chose the right tool for 1 of 5 document questions. With this step, all 5 were answered correctly. A larger test is in [EVALUATION.md](EVALUATION.md).

**Why 0.55.** In a test with 6 short passages, the right passage for 7 questions scored 0.60 to 0.79, and 5 unrelated questions scored at most 0.51.

**Why SQLite and not Chroma.** Windows Application Control blocks a file Chroma needs. Comparing every chunk is simple and fast enough for a personal collection. A vector database becomes worthwhile above roughly 100,000 chunks.

## Evidence or general knowledge?

Each answer ends with either **Sources consulted** or **(No documents or web pages were used.)**. The source list shows what the model was given. It does not prove that the answer is right, and a listed passage may not have been needed.

## Limits

- A follow-up such as "and for managers?" is searched as written, without the earlier question.
- The embedding model works best in English.
- Scanned PDFs have no text to search.
- Questions about a whole document ("summarise it") need `read_document`, because RAG only finds passages.
- A malicious document can still mislead the model. Its text is marked as untrusted, and web searches then need approval.
