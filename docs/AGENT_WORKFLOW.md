# ResearchAI Agent: Workflow

> **Status (2026-12-29):** everything here is built and measured, see [EVALUATION.md](EVALUATION.md).
> The phase shown beside each workflow is when it was built.
> The project plan is in [PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md).
>
> The diagrams use Mermaid. GitHub displays them automatically. In VS Code, open the preview with `Ctrl+Shift+V`; if you see code instead of a diagram, install a Mermaid preview extension.

## Contents

1. [Complete workflow](#1-complete-workflow)
2. [Agent loop](#2-agent-loop-phase-3)
3. [One tool call in detail](#3-one-tool-call-in-detail-phase-3)
4. [Choosing a tool](#4-choosing-a-tool-phases-3-and-4)
5. [Memory](#5-memory-workflow-phase-5)
6. [RAG](#6-rag-workflow-phase-6)
7. [Research and reports](#7-research-and-report-workflow-phase-7)
8. [Errors](#8-error-workflow-phase-3-onward)
9. [Security checkpoints](#9-security-checkpoints-phases-3-to-7)
10. [Development workflow](#10-development-workflow-all-phases)

---

## 1. Complete workflow

```mermaid
flowchart TD
    A[Voice, typed text or web page] --> P[Prepare new documents]
    P --> D{What is it?}
    D -->|Starts with research, or research mode| E[Research workflow, section 7]
    D -->|Clear command, such as open Notepad| C[Run the tool at once, without the LLM]
    D -->|Anything else| R[Search the documents]
    R --> F[Agent loop, section 2]
    C --> I[Save to memory]
    E --> I
    F --> I
    I --> J[Show or speak the answer, with sources]
```

A sentence can hold several commands: "open Notepad and remind me to call Rahul at 5:30". If a name is not found, the agent asks "Did you mean ...?" first.

## 2. Agent loop (Phase 3)

This is the heart of the project.

```mermaid
flowchart TD
    A[Build messages: instructions, history, request, tool list] --> L{Loop limit reached?}
    L -->|Yes| S[Stop and explain what is incomplete]
    L -->|No| B[Send to the LLM]
    B --> C{What did it return?}
    C -->|Final answer| Z[Return the answer]
    C -->|Tool request| D[Validate, check policy, run the tool]
    D --> E[Add the result or error to the messages]
    E --> L
```

| Step | Done by |
|---|---|
| Understand the request, suggest a tool, write the answer | LLM |
| Validate, allow or refuse, run, log, count loops, stop | Python code |

**Current limits**, set in `researchai/agent/executor.py`:

| Limit | Value |
|---|---|
| Maximum loops per request | 8 |
| Tool calls in one model reply | 5 |
| Timeout per tool call | 20 seconds |
| Length of a request | 4,000 characters |

## 3. One tool call in detail (Phase 3)

```mermaid
sequenceDiagram
    participant U as User
    participant E as AgentExecutor
    participant M as LLM
    participant R as ToolRegistry
    participant P as Policy
    participant T as Calculator
    U->>E: What is 48273 * 9164?
    E->>M: Messages and tool list
    M-->>E: Request calculator
    E->>R: Is this tool registered? Are the arguments valid?
    R-->>E: Yes
    E->>P: Is this call allowed?
    P-->>E: Allow
    E->>T: Run 48273 * 9164
    T-->>E: 442373772
    E->>M: All messages plus the result
    M-->>E: Final answer
    E-->>U: The result is 442373772
```

The model's request is only data:

```json
{"name": "calculator", "arguments": {"expression": "48273 * 9164"}}
```

Nothing runs until Python runs it. The full message list is sent the second time because the model remembers nothing between calls.

The `AuditLogger` records the request, the policy decision and the result.

## 4. Choosing a tool (Phases 3 and 4)

The LLM reads each tool's name and description and picks one. Clear descriptions therefore matter.

| Request | Expected choice |
|---|---|
| "Explain what a loop is" | No tool |
| "What is 18.5% of 72,340?" | Calculator |
| "What happened in AI today?" | Web search |
| "Summarise the file I uploaded" | Document reader, or document search for a specific question |
| "What did I tell you last week?" | Memory search |
| "Open Spotify", "remind me at 5" | No choice needed: Python recognises clear commands itself |
| "What do my documents say about refunds?" | Document search. Python also does this itself before every question (section 6) |

The model can choose badly, so Python also searches the web itself: when a question is clearly about something current, or when the model answers that it does not know. Questions with words such as "my" or "our" are not sent automatically. [EVALUATION.md](EVALUATION.md) shows how often the choice is right.

## 5. Memory workflow (Phase 5)

```mermaid
flowchart LR
    A[New message] --> B[Load this conversation from SQLite]
    B --> C{Fits the context limit?}
    C -->|Yes| E[Run the agent]
    C -->|No| D[Leave out the oldest questions]
    D --> E
    E --> F[Save the new messages]
```

- **Short-term memory:** the messages sent to the model now.
- **Long-term memory:** everything saved in SQLite. Trimming changes what is sent, not what is saved.

Details are in [MEMORY_DESIGN.md](MEMORY_DESIGN.md).

## 6. RAG workflow (Phase 6)

**Part A: preparing a document (once per file)**

```mermaid
flowchart LR
    A[File in data/uploads] --> B[Check type and size]
    B --> C[Extract text]
    C --> D[Clean]
    D --> E[Split into chunks]
    E --> F[Create embeddings]
    F --> G[(SQLite)]
```

**Part B: answering a question**

```mermaid
flowchart TD
    A[Question] --> B[Create its embedding]
    B --> C[Compare with every stored chunk]
    C --> D{Relevant chunks found?}
    D -->|No| E[The model answers without document evidence]
    D -->|Yes| F[Give the chunks and source labels to the LLM]
    F --> G[Answer with document and page]
```

An **embedding** is a list of numbers representing meaning. Texts with similar meanings have similar numbers, so the search can match ideas and not only exact words.

Python starts this search for **every** question, because the small model often forgets to. Details are in [RAG_ARCHITECTURE.md](RAG_ARCHITECTURE.md).

## 7. Research and report workflow (Phase 7)

```mermaid
flowchart TD
    A[Research request] --> B[LLM splits it into 2 to 4 questions]
    B --> C[Web search for every question]
    C --> D[Document search for every question]
    D --> E[LLM picks quotes from the passages]
    E --> F{Is the quote really in its source?}
    F -->|No| X[Remove it and say so under Limitations]
    F -->|Yes| G[Keep it with its source number]
    G --> H[LLM writes title, summary and conclusion]
    H --> I[Python builds the report and saves it in data/reports]
```

The steps are fixed in Python (`researchai/research.py`), and run once in this order. All web searches finish before any document is read, so private text cannot reach a search query.

If there is no evidence, the report has no conclusion. The check proves that a quote exists in its source. It does not prove that the source is right or that the quote answers the question. The summary and conclusion are marked "not checked".

## 8. Error workflow (Phase 3 onward)

| Problem | What the agent does |
|---|---|
| LLM unreachable | Shows a clear message and keeps the chat open. Automatic retries are not built yet |
| Empty LLM reply | Asks again, counted against the loop limit |
| Unknown tool | Refuses, logs it, tells the LLM |
| Invalid arguments | Returns the validation error so the LLM can correct it |
| Policy denies the call | Does not run it, logs it, tells the LLM |
| Tool fails or times out | Returns the error so the LLM can try another way |
| Search finds nothing | Tells the LLM, which can try other words or say so |
| App, file or folder not found | Asks "Did you mean ...?" for names that sound similar |
| Unreadable document | Tells the user, for example that a scanned PDF has no text |
| Loop limit reached | Stops and explains what is incomplete |

The agent must never invent a result to hide a failure.

## 9. Security checkpoints (Phases 3 to 7)

```mermaid
flowchart LR
    A[User input] --> C1{{Check 1}}
    C1 --> B[LLM]
    B --> C2{{Check 2}}
    C2 --> T[Tool]
    T --> C3{{Check 3}}
    C3 --> B
    B --> C4{{Check 4}}
    C4 --> O[Final response]
```

| Checkpoint | Control | Risk it addresses |
|---|---|---|
| 1. User input | Length and format | Empty, oversized or malformed requests |
| 2. Tool request | Allowlist, arguments, policy decision | Suspicious or unauthorized actions |
| 3. Tool output and documents | Size limit, marked as untrusted data | Oversized content, hidden instructions (reduced, not stopped) |
| 4. Final response | Quotes in reports are checked. The web page never loads images from answers | Invented quotes, private text leaking through an image address |

**Actions on the computer:** closing apps, typing, screenshots and locking run at once when you ask for them clearly. If the model chooses one itself, you are asked first.

**Protecting documents:** after a document or an earlier chat has been read, every web search in that conversation needs the user's approval. Otherwise, a malicious document could tell the model to put private text into a search query.

Marking content as untrusted lowers the risk but does not stop every prompt injection. The stronger protection is that Python limits what a misled model can do.

## 10. Development workflow (all phases)

```mermaid
flowchart LR
    A[Learn the concept] --> B[Build one small part]
    B --> C[Run it]
    C --> D[Test it]
    D --> E{Works?}
    E -->|No| F[Debug]
    F --> C
    E -->|Yes| G[Update the docs]
    G --> H[Commit to Git]
    H --> I[Next part]
```

**Phase order:**

```text
0 Fundamentals → 1 Setup → 2 LLM chat → 3 Agent loop → 4 Tools → 5 Memory
→ 6 RAG → 7 Research reports → Voice control → 8 Backend and web page → 9 Evaluation
```
