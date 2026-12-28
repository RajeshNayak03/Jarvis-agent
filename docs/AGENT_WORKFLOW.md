# ResearchAI Agent: Workflow

> **Status (2026-12-28):** sections 2 to 6 are built. The rest is planned design, except the parts of sections 8 and 9 that belong to Phases 3 to 6.
> The phase shown beside each workflow is when it will be built.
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
    A[User sends a request] --> B[Validate the input]
    B --> C[Load conversation memory]
    C --> D{Complex research?}
    D -->|No| F[Run the agent loop]
    D -->|Yes| E[Create a plan of subtasks]
    E --> G[Run the agent loop for each subtask]
    G --> H[Write the report with sources]
    F --> I[Save to memory]
    H --> I
    I --> J[Show the answer and sources]
```

The planning branch is added in Phase 7. Until then, every request goes straight to the agent loop.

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
| "What do my documents say about refunds?" | Document search. Python also does this itself before every question (section 6) |

The model can choose badly, so Phase 9 measures how often it is right.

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

**Part A: preparing a document (once per upload)**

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
    A[Research request] --> B[Plan subtasks]
    B --> C[Research the next subtask]
    C --> D[Save findings and sources]
    D --> E{More subtasks?}
    E -->|Yes| C
    E -->|No| F{Enough evidence?}
    F -->|No, and within limits| B
    F -->|Yes, or limit reached| G[Write the report]
    G --> H[Check each citation against saved sources]
    H --> I[Return the report]
```

**Example:** "Research the top technologies used in modern AI agent architectures."

1. Identify the main technologies.
2. Search for authoritative sources.
3. Compare capabilities.
4. Find practical use cases.
5. Summarise the findings.
6. Write the report.

The user sees progress for each subtask. If the evidence is thin, the report says so under **Limitations**. The citation check confirms that a source was really retrieved; whether it supports the claim is evaluated in Phase 9.

## 8. Error workflow (Phase 3 onward)

| Problem | What the agent does |
|---|---|
| LLM unreachable | Shows a clear message and keeps the chat open. Automatic retries are not built yet |
| Empty LLM reply | Asks again, counted against the loop limit |
| Unknown tool | Refuses, logs it, tells the LLM |
| Invalid arguments | Returns the validation error so the LLM can correct it |
| Policy denies the call | Does not run it, logs it, tells the LLM |
| Tool fails or times out | Returns the error so the LLM can try another way |
| Search finds nothing | Tries different wording, or says nothing was found |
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
| 4. Final response | Citation check (Phase 7) | Invented sources |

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
→ 6 RAG → 7 LangGraph → 8 Backend and UI → 9 Evaluation
```
