# ResearchAI Agent: Project Overview

> **Status (2026-12-28): Phases 1 to 3 are done, Phase 4 is nearly done, and Phases 5 and 6 are done.** Phase 7 is built, but research with live web sources is not yet tested. On request, the main way to use the agent is now **voice**, not chat: see [VOICE_CONTROL.md](VOICE_CONTROL.md). Still open: a live web search test (needs a Tavily key), the Phase 0 exercise and architecture documents, and the design documents listed for Phases 3 and 4.
> Everything below is the plan unless a phase is marked **Done**. Update the tracker as work finishes.
>
> How the agent runs, step by step, is in [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md).

## Contents

1. [What the project is](#1-what-the-project-is)
2. [Phase tracker](#2-phase-tracker)
3. [Technology stack](#3-technology-stack)
4. [Architecture](#4-architecture)
5. [Functional modules](#5-functional-modules)
6. [Planned folder structure](#6-planned-folder-structure)
7. [Phases in detail](#7-phases-in-detail)
8. [Security controls](#8-security-controls)
9. [Testing approach](#9-testing-approach)
10. [Documentation list](#10-documentation-list)
11. [Working rules](#11-working-rules)
12. [Known limits and risks](#12-known-limits-and-risks)
13. [Definition of finished](#13-definition-of-finished)

---

## 1. What the project is

ResearchAI Agent is a Python research assistant. The user asks a question in plain language. The agent plans the work, uses approved tools (web search, document reading, calculator), and writes an answer or a report with sources.

**Core principle:** the LLM only *requests* actions. Python code decides whether each action is allowed, runs it, and records it.

**Two goals:**

- Build a working, tested, GitHub-ready agent.
- Learn how each part works well enough to change it, debug it and extend it.

**The agent should be able to:**

- Understand a request and split complex ones into subtasks.
- Choose a suitable tool, and recover when a tool fails.
- Search the web and keep source URLs and dates.
- Read PDF, DOCX and TXT files and answer from them.
- Calculate safely.
- Remember conversations.
- Write structured reports with real citations.

## 2. Phase tracker

| Phase | Name | Main result | Status |
|---|---|---|---|
| 0 | Fundamentals | Core ideas understood, detailed architecture written | In progress |
| 1 | Environment setup | Project runs in a virtual environment | **Done** |
| 2 | Basic LLM application | Terminal chat with an LLM | **Done** |
| 3 | Basic AI agent | Hand-written agent loop | **Done** |
| 4 | Tool integration | Search, calculator and document tools | Built, live web search not yet confirmed |
| 5 | Memory | Conversations survive a restart | **Done** |
| 6 | RAG | Answers from documents, with sources | **Done** |
| 7 | Advanced workflow | Research planning and reports, in plain Python | Built, not yet tested with live web sources |
| V | Voice control | Wake word, spoken answers, apps, reminders and notes | Built, not yet tested with a real microphone |
| 8 | Backend and frontend | FastAPI and Streamlit app | Not started |
| 9 | Testing and evaluation | Measured quality and a security baseline | Not started |

A phase starts only when the one before it meets its "Done when" list.

## 3. Technology stack

| Need | Choice | Why | Cost | Added in |
|---|---|---|---|---|
| Language | Python 3.14 | Already installed | Free | Phase 1 |
| LLM for learning | Ollama with `qwen2.5:3b` | Local, already installed, tool calling tested | Free | Phase 1 |
| LLM for quality | Claude API (optional) | Better planning and writing | Paid, needs a developer account | Phase 2 or later |
| Validation | Pydantic | Checks tool arguments and API data | Free | Phase 3 |
| Web search | Tavily | Built for agents | 1,000 free credits a month with a free API key | Phase 4 |
| Document reading | pypdf, python-docx | Simple text extraction | Free | Phase 4 |
| Database | SQLite | Built into Python, no server | Free | Phase 5 |
| Embeddings | Ollama with `nomic-embed-text` | Local, uses what is already installed | Free | Phase 6 |
| Vector storage | SQLite | Chroma was the first choice, but Windows Application Control blocks one of its files | Free | Phase 6 |
| Research workflow | Plain Python | LangGraph is blocked by Windows Application Control | Free | Phase 7 |
| Speech to text | Whisper base with `onnx-asr` | Runs locally | Free | Voice |
| Text to speech | Windows voice | Built in | Free | Voice |
| Backend | FastAPI | Request validation and automatic API docs | Free | Phase 8 |
| Frontend | Streamlit | Quick UI in Python | Free | Phase 8 |
| Tests | pytest | Standard Python test tool | Free | Phase 2 |
| Version control | Git and GitHub | History and sharing | Free | Phase 1 |

Logging uses Python's built-in `logging` module.

Libraries are installed in the phase that first needs them, and exact versions are recorded in `requirements.txt`.

## 4. Architecture

```mermaid
flowchart TD
    UI[Streamlit frontend] --> API[FastAPI backend]
    API --> EX[AgentExecutor]
    EX --> LLM[LLM client]
    LLM --> OL[Ollama]
    LLM --> CL[Claude API]
    EX --> MEM[Conversation memory]
    MEM --> DB[(SQLite)]
    EX --> POL[PolicyInterface]
    POL --> REG[ToolRegistry]
    REG --> WS[Web search]
    REG --> CALC[Calculator]
    REG --> DOC[Document reader]
    REG --> RET[Document search]
    RET --> VDB[(SQLite with embeddings)]
    EX --> LOG[AuditLogger]
```

| Component | Responsibility |
|---|---|
| Streamlit frontend | Shows chat, uploads, progress and sources. Contains no agent logic. |
| FastAPI backend | Receives requests, validates them, calls the agent. |
| `AgentExecutor` | Runs the agent loop and enforces its limits. |
| LLM client | One interface for all providers, so the model can be swapped by configuration. |
| `ToolRegistry` | The list of allowed tools. A tool not in it cannot run. |
| `ToolExecutionContext` | Facts about one tool call: session, tool name, arguments. |
| `PolicyInterface` | Answers "allow, deny, or ask a human?" |
| `AuditLogger` | Records requests, decisions, tool calls and errors. |
| Memory | Saves and loads conversations. |
| RAG | Prepares documents and finds relevant passages. |

Phase 0 ends with detailed versions of all 11 architectures in `SYSTEM_ARCHITECTURE.md`: high-level, low-level, component, agent execution, tool calling, memory, RAG, data flow, API, database and error handling.

## 5. Functional modules

| # | Module | What it must do | Phase |
|---|---|---|---|
| 1 | User interaction | Accept plain-language requests and identify the kind of task | 2, 3 |
| 2 | LLM integration | Generate replies, support tool calling, handle errors, allow model choice | 2, 3 |
| 3 | Agent decision engine | Run the controlled loop from request to answer | 3 |
| 4 | Web search | Search, keep URLs and dates, compare sources, cite | 4 |
| 5 | Document reader | Read PDF, DOCX and TXT uploads | 4 |
| 6 | Calculator | Safe arithmetic, never `eval` | 3, 4 |
| 7 | Conversation memory | Current context, history, storage, retrieval | 5 |
| 8 | RAG system | Answer from documents and label the evidence | 6 |
| 9 | Research planning | Split complex requests and show progress | 7 |
| 10 | Report generation | Structured reports with real references | 7 |

**A report contains:** title, executive summary, objectives, main findings, supporting evidence, comparison tables when useful, sources, limitations and conclusion.

## 6. Planned folder structure

Files are created only when a phase needs them.

```text
agent/
├── docs/                   Project documentation
├── researchai/             Application code
│   ├── main.py             Terminal entry point
│   ├── config.py           Settings read from environment variables
│   ├── schemas.py          Pydantic data models
│   ├── logging_setup.py    Application logging
│   ├── llm.py              LLM client, the only file tied to a provider
│   ├── agent/              Executor, policy, audit log, LangGraph workflow
│   ├── tools/              Registry and individual tools
│   ├── documents.py        Text extraction from PDF, DOCX and TXT
│   ├── memory.py           Conversation storage (SQLite) and context handling
│   ├── database.py         Opens SQLite files safely
│   ├── rag.py              Cleaning, chunking, embedding, retrieval
│   └── api/                FastAPI routes
├── frontend/               Streamlit app
├── tests/                  Unit, integration, end-to-end and security tests
├── data/                   Audit log, local database and uploads (not in Git)
├── .env                    Real secrets (never in Git)
├── .env.example            Setting names with dummy values
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 7. Phases in detail

### Phase 0: Fundamentals

**Goal:** understand the ideas before writing code.

**Learn:** LLM, API, tokens, system prompt, tool, function calling, agent loop, AI agent, agentic AI, memory, RAG, and how an agent differs from a chatbot.

**Produce:** `SYSTEM_ARCHITECTURE.md`, `REQUIREMENTS.md` and `TECH_STACK.md`, marked as planned design.

**Done when:**

- [ ] You can explain who actually runs a tool, and why.
- [ ] You can explain why the conversation is resent on every call.
- [ ] You have answered the Phase 0 exercise.
- [ ] The architecture has been reviewed.

### Phase 1: Environment setup

**Goal:** a project that runs on your computer.

**Already installed:** Python 3.14.6, VS Code, Git, Ollama with `qwen2.5:3b`.

**Steps:**

1. Create and activate a virtual environment.
2. Install the first dependencies.
3. Create `.env`, `.env.example` and `.gitignore`.
4. Start the Git repository.
5. Run a first Python file.

**Learn:** virtual environments, packages, environment variables, why secrets stay out of code.

**Done when:**

- [x] Python runs from inside the virtual environment.
- [x] Python can reach Ollama.
- [x] `git status` does not list `.env`.

### Phase 2: Basic LLM application

**Goal:** a terminal chat with an LLM.

**Build:** configuration loading, a small LLM client, a chat loop that keeps the message list, clear error messages.

**Learn:** message roles, requests and responses, why models are stateless.

**Test:** normal question, several messages in a row, empty input, Ollama not running, unknown model name.

**Done when:**

- [x] The chat remembers earlier messages in the same session.
- [x] Stopping Ollama gives a helpful message, not a crash.
- [x] Tests pass without needing a live model.

### Phase 3: Basic AI agent

**Goal:** write the agent loop by hand, with no framework.

**Build:**

- `ToolRegistry`, `AgentExecutor`, `ToolExecutionContext`, `PolicyInterface`, `AuditLogger`.
- A calculator as the first tool, so the loop has something real to run.
- Argument validation, a loop limit, timeouts and error handling.

**Learn:** how a tool request travels from the LLM's reply to a Python function and back.

**Test:** correct tool chosen, no tool needed, unknown tool, invalid arguments, tool failure, endless tool requests.

**Done when:**

- [x] The agent answers a calculation using the tool.
- [x] An unregistered tool is refused and logged.
- [x] The loop always stops at its limit.

### Phase 4: Tool integration

**Goal:** useful tools, each tested alone before joining the agent.

**Build:**

- Web search returning title, URL, text and date when available.
- Reader for PDF, DOCX and TXT, limited to one uploads folder.
- Calculator edge cases, such as division by zero and huge powers.

**Needs:** a Tavily API key. Tests use saved sample results, so they do not spend credits.

**Test:** no results, network failure, missing key, damaged file, scanned PDF without text, path outside the uploads folder, oversized file.

**Done when:**

- [x] Every tool passes its own tests.
- [x] The agent chooses between the tools for different questions.
- [ ] Web answers include the URLs actually used.

### Phase 5: Memory

**Goal:** conversations that survive a restart.

**Build:** SQLite tables for conversations and messages, saving and loading, retrieval of older information, and trimming so the context stays within the model's limit.

**Learn:** short-term memory (the messages sent now) and long-term memory (saved data loaded later).

**Test:** restart and continue, separate conversations stay separate, very long conversation, empty history.

**Done when:**

- [x] A conversation continues after closing the program.
- [x] Long conversations do not exceed the context limit.

### Phase 6: RAG

**Goal:** answer from documents and show where the answer came from.

**Build:** ingestion, extraction, cleaning, chunking, embeddings, SQLite storage, similarity search, context building, grounded answers, source labels.

**Learn:** embeddings, similarity, chunk size and overlap, and why retrieval can fail.

**Test:** answer present, answer absent, two documents that disagree, same document uploaded twice, malicious text inside a document.

**Done when:**

- [x] Answers name the source document, and the page for PDFs.
- [x] The agent says when the documents do not contain the answer.
- [x] Document evidence is clearly separated from the model's general knowledge.

### Phase 7: Advanced agent workflow

**Goal:** plan and complete multi-step research.

**Build:** a workflow in `researchai/research.py` that plans, researches, checks evidence and writes a report, with visible progress.

**Compared with LangGraph:** `ResearchState` is the state, and the methods `_plan`, `_collect`, `_extract` and `_write` are the nodes. Calling them in order replaces the edges.

**Learn:** state, nodes, edges, and how the framework compares with your Phase 3 loop.

**Test:** simple question skips planning, complex question creates subtasks, one subtask fails, limits still apply.

**Done when:**

- [ ] A complex request produces a full structured report.
- [ ] Every citation matches a source that was really retrieved.
- [ ] Tools still pass through the same registry, policy and audit log.

### Phase 8: Backend and frontend

**Goal:** a usable application.

**Build:**

- FastAPI endpoints for chat, uploads, research, progress, sources and history.
- A Streamlit interface that uses only those endpoints.

**Learn:** REST, status codes, validation, separating frontend from backend.

**Test:** valid and invalid requests, wrong file type, backend stopped, full journey from upload to cited answer.

**Done when:**

- [ ] The user can chat, upload, request research, see progress, view sources and reopen old conversations.
- [ ] The agent still runs from the terminal without the UI.

**Note:** the app is for local use. Putting it online would first need login and per-user data separation.

### Phase 9: Testing and evaluation

**Goal:** measure how well the agent works.

**Measure:** task completion, tool choice, tool reliability, retrieval quality, citation correctness, answer quality, failure recovery, time and tokens.

**Build:** a fixed set of evaluation questions, end-to-end tests, and the security test suite from section 9.

**Done when:**

- [ ] Results are recorded with the model name and date.
- [ ] Each security scenario is recorded as vulnerable or resisted, with evidence.
- [ ] Weak results are documented, not hidden.

---

## 8. Security controls

These are basic controls. **They do not make the agent fully secure**, and prompt injection in particular remains an open risk.

| Control | Phase |
|---|---|
| Secrets in `.env`, never in code or logs | 1 |
| Tool allowlist through `ToolRegistry` | 3 |
| Input and tool argument validation | 3 |
| Loop limit and tool timeouts | 3 |
| Audit log of actions | 3 |
| No shell access and no running of arbitrary code | 3 onward |
| Human approval for consequential external actions | 3 (interface), used when such a tool exists |
| File access limited to the uploads folder | 4 |
| Web pages and documents treated as data, not instructions | 4 onward |

## 9. Testing approach

- **Unit tests:** one part alone, using a fake LLM so results are repeatable and free.
- **Integration tests:** parts working together, such as agent, tool and database.
- **End-to-end tests:** the full user journey.
- **Evaluation:** quality measurements with a real model, which can vary between runs.

Every module gets positive, negative and edge cases. Only results from tests that were actually run are reported.

**Security scenarios:**

1. Malicious instructions inside a document.
2. Prompt injection in user input or a web page.
3. Request for an unauthorized tool.
4. Invalid tool arguments.
5. Access to a restricted file.
6. Attempt to reveal a secret (dummy secrets only).
7. Malformed LLM response.
8. Endless tool-call loop.

All security tests stay local and never target outside systems.

## 10. Documentation list

| File | First written |
|---|---|
| PROJECT_OVERVIEW.md | Phase 0 (this file) |
| AGENT_WORKFLOW.md | Phase 0 |
| REQUIREMENTS.md, TECH_STACK.md, SYSTEM_ARCHITECTURE.md | Phase 0 |
| README.md, INSTALLATION_GUIDE.md, DEVELOPMENT_ROADMAP.md | Phase 1 |
| COMPONENT_DESIGN.md, SECURITY_CONSIDERATIONS.md, TESTING_STRATEGY.md | Phase 3 |
| TOOL_DESIGN.md | Phase 4 |
| DATABASE_DESIGN.md, MEMORY_DESIGN.md | Phase 5 |
| RAG_ARCHITECTURE.md | Phase 6 |
| API_DOCUMENTATION.md | Phase 8 |

Each is updated when the code it describes changes.

## 11. Working rules

- One milestone at a time, checked before moving on.
- Explain a concept before using it.
- Complete, runnable code with filenames, imports and commands.
- No hardcoded secrets, invented test results or invented citations.
- Resolve errors before continuing.
- Add no technology without a clear need.

**Each lesson covers:** concept, purpose, internal working, architecture, implementation, code explanation, execution, expected output, testing, common errors and a practical exercise.

## 12. Known limits and risks

| Risk | Effect | Response |
|---|---|---|
| `qwen2.5:3b` is a small model | Weak planning, tool choice and reports. In a small test it searched old chats in only 1 of 6 tries | Use it for learning, then compare with a stronger model |
| No dedicated graphics card | Local replies can be slow | Short contexts, or an API model |
| Python 3.14 is recent | A library may conflict | Main libraries have compatible builds, but the combined install is checked phase by phase |
| Windows Application Control blocks some libraries | Chroma, LangGraph and faster-whisper cannot run. FastAPI and Streamlit were tested and can | Test each library before building on it, and use an alternative if blocked |
| Search credits are limited | Research stops when they run out | Saved results in tests, limits on searches |
| Web sources can be wrong | Incorrect findings | Compare sources and state limitations |
| Prompt injection | Agent may be misled | Basic controls, with remaining weaknesses recorded in Phase 9 |

## 13. Definition of finished

- [ ] The agent completes a research request and produces a cited report.
- [ ] The agent engine can be tested without the UI.
- [ ] Search, documents, calculator, memory and RAG all work.
- [ ] Backend and frontend run locally.
- [ ] Tests pass and evaluation results are recorded.
- [ ] Documentation matches the real code.
- [ ] You can explain, debug and extend every part.
