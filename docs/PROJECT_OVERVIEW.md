# ResearchAI Agent: Project Overview

> **Status (2026-12-29): Phases 1 to 9 and voice control are built.** Quality and security are measured, and the weak results are listed in [EVALUATION.md](EVALUATION.md).
> Still open: a web search with live results (needs a Tavily key), a check of the latest voice fixes with a microphone, and the Phase 0 exercise.
>
> How the agent runs, step by step, is in [AGENT_WORKFLOW.md](AGENT_WORKFLOW.md).

## Contents

1. [What the project is](#1-what-the-project-is)
2. [Phase tracker](#2-phase-tracker)
3. [Technology stack](#3-technology-stack)
4. [Architecture](#4-architecture)
5. [Functional modules](#5-functional-modules)
6. [Folder structure](#6-folder-structure)
7. [Phases in detail](#7-phases-in-detail)
8. [Security controls](#8-security-controls)
9. [Testing approach](#9-testing-approach)
10. [Documentation list](#10-documentation-list)
11. [Working rules](#11-working-rules)
12. [Known limits and risks](#12-known-limits-and-risks)
13. [Definition of finished](#13-definition-of-finished)

---

## 1. What the project is

ResearchAI is a personal assistant for Windows, written in Python. You speak ("Jarvis, ..."), type, or use a web page. It carries out commands on the computer, answers questions, and writes reports with sources.

**Changes to the first plan:** it began as a typed research assistant. On request, voice became the main way to use it, and it can now control apps, files and music. Everything must be free and run on this computer, so there is no paid model. LangGraph and Chroma were replaced because Windows blocks them.

**Core principle:** the LLM only *requests* actions. Python code decides whether each action is allowed, runs it, and records it.

**Two goals:**

- Build a working, tested, GitHub-ready agent.
- Learn how each part works well enough to change it, debug it and extend it.

**The agent should be able to:**

- Obey spoken commands: open and close apps, websites and files, type text, control music.
- Set reminders and timers, and keep notes and lists.
- Split a research request into subtasks.
- Choose a suitable tool, and recover when a tool fails.
- Search the web and keep source URLs and dates.
- Read PDF, DOCX and TXT files and answer from them.
- Calculate safely.
- Remember conversations.
- Write structured reports with real citations.

## 2. Phase tracker

| Phase | Name | Main result | Status |
|---|---|---|---|
| 0 | Fundamentals | Core ideas understood | In progress, exercise open |
| 1 | Environment setup | Project runs in a virtual environment | **Done** |
| 2 | Basic LLM application | Terminal chat with an LLM | **Done** |
| 3 | Basic AI agent | Hand-written agent loop | **Done** |
| 4 | Tool integration | Search, calculator and document tools | Built, live web results not yet confirmed |
| 5 | Memory | Conversations survive a restart | **Done** |
| 6 | RAG | Answers from documents, with sources | **Done** |
| 7 | Advanced workflow | Research planning and reports, in plain Python | **Done** with documents, not yet confirmed with live web results |
| V | Voice control | Wake word, spoken answers, apps, reminders and notes | Built and in use, latest listening fixes not yet confirmed |
| 8 | Backend and frontend | FastAPI and Streamlit app, see [WEB_APP.md](WEB_APP.md) | **Done** |
| 9 | Testing and evaluation | Measured quality and a security baseline, see [EVALUATION.md](EVALUATION.md) | **Done**, weak results still open |

A phase starts only when the one before it meets its "Done when" list.

## 3. Technology stack

| Need | Choice | Why | Cost | Added in |
|---|---|---|---|---|
| Language | Python 3.14 | Already installed | Free | Phase 1 |
| LLM for learning | Ollama with `qwen2.5:3b` | Local, already installed, tool calling tested | Free | Phase 1 |
| Validation | Pydantic | Checks tool arguments and API data | Free | Phase 3 |
| Web search | Tavily | Built for agents | Free shared limit, or 1,000 credits a month with a free key | Phase 4 |
| Document reading | pypdf, python-docx | Simple text extraction | Free | Phase 4 |
| Database | SQLite | Built into Python, no server | Free | Phase 5 |
| Embeddings | Ollama with `nomic-embed-text` | Local, uses what is already installed | Free | Phase 6 |
| Vector storage | SQLite | Chroma was the first choice, but Windows Application Control blocks one of its files | Free | Phase 6 |
| Research workflow | Plain Python | LangGraph is blocked by Windows Application Control | Free | Phase 7 |
| Speech to text | Whisper base with `onnx-asr` | Runs locally. faster-whisper is blocked by Windows | Free | Voice |
| Text to speech | Windows voice | Built in | Free | Voice |
| Backend | FastAPI | Request validation and automatic API docs | Free | Phase 8 |
| Frontend | Streamlit | Quick UI in Python | Free | Phase 8 |
| Tests | pytest | Standard Python test tool | Free | Phase 2 |
| Version control | Git and GitHub | History and sharing | Free | Phase 1 |

Actions are recorded by `AuditLogger` in `data/audit.jsonl`.

Libraries are installed in the phase that first needs them, and exact versions are recorded in `requirements.txt`.

## 4. Architecture

```mermaid
flowchart TD
    V[Voice: Jarvis] --> ST[Clear command or question?]
    T[Typed version] --> ST
    UI[Streamlit page] --> API[FastAPI backend]
    API --> ST
    ST -->|Question| EX[AgentExecutor]
    ST -->|Clear command| POL
    ST -->|Research| RW[ResearchWorkflow]
    RW --> LLM
    RW --> POL
    EX --> LLM[LLM client]
    LLM --> OL[Ollama]
    EX --> MEM[Conversation memory]
    MEM --> DB[(SQLite)]
    EX --> POL[Policy]
    POL --> REG[ToolRegistry]
    REG --> WS[Web search]
    REG --> CALC[Calculator]
    REG --> DOC[Document reader]
    REG --> PC[Apps, files, music, typing]
    REG --> AS[Reminders and notes]
    REG --> RET[Document search]
    RET --> VDB[(SQLite with embeddings)]
    EX --> LOG[AuditLogger]
```

| Component | Responsibility |
|---|---|
| Voice | Listens for "Jarvis", turns speech into text and speaks the answer. |
| Streamlit frontend | Shows chat, documents, progress, reports and sources. Contains no agent logic. |
| FastAPI backend | Receives requests, validates them, calls the agent. |
| `AgentExecutor` | Runs the agent loop and enforces its limits. |
| `ResearchWorkflow` | Plans, collects evidence, checks quotes and writes the report. |
| LLM client | The only file that talks to Ollama. The model is chosen in `.env`. |
| `ToolRegistry` | The list of allowed tools. A tool not in it cannot run. |
| `ToolExecutionContext` | Facts about one tool call: session, tool name, arguments. |
| `PolicyInterface` | Answers "allow, deny, or ask a human?" |
| `AuditLogger` | Records requests, decisions, tool calls and errors. |
| Memory | Saves and loads conversations. |
| RAG | Prepares documents and finds relevant passages. |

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
| 11 | Voice control | Hear commands, act, and speak answers | Voice |
| 12 | Computer control | Apps, files, typing, music, screenshots, screen lock | Voice |
| 13 | Reminders and notes | Announce reminders, keep notes and lists | Voice |
| 14 | Web page | Chat, documents, research and history in the browser | 8 |

**A report contains:** title, executive summary, objectives, main findings with exact quotes, conclusion, limitations and sources. The parts written by the model are marked "not checked".

## 6. Folder structure

```text
agent/
├── docs/                   These guides
├── researchai/             Application code
│   ├── voice.py            Voice version: listening and speaking
│   ├── main.py             Typed version, and what all versions share
│   ├── api.py              Backend for the web page, starts both
│   ├── autostart.py        Turns starting with Windows on or off
│   ├── voice_test.py       Compares speech models with your own voice
│   ├── commands.py         Recognises clear commands without the LLM
│   ├── clarify.py          Asks "Did you mean ...?"
│   ├── suggest.py          Finds names that sound similar
│   ├── research.py         Research workflow and reports
│   ├── rag.py              Prepares and searches documents
│   ├── documents.py        Text from PDF, DOCX and TXT
│   ├── memory.py           Saved conversations
│   ├── reminders.py        Reminders and timers
│   ├── database.py         Opens SQLite files safely
│   ├── llm.py              LLM client, the only file tied to Ollama
│   ├── config.py           Settings from .env and file locations
│   ├── agent/              Agent loop, policy and audit log
│   └── tools/              Registry and tools
├── frontend/               Web page, see WEB_APP.md
├── .streamlit/config.toml  Settings and theme of the web page
├── tests/                  Automated tests
├── data/                   Your chats, documents, notes and reports (not in Git)
├── .env                    Real secrets (never in Git)
├── .env.example            Setting names with dummy values
├── requirements.txt
└── README.md
```

---

## 7. Phases in detail

### Phase 0: Fundamentals

**Goal:** understand the ideas before writing code.

**Learn:** LLM, API, tokens, system prompt, tool, function calling, agent loop, AI agent, agentic AI, memory, RAG, and how an agent differs from a chatbot.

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

**Test:** invented quotes are removed, no evidence means no conclusion, bad model replies, web searches finish before documents are read.

**Done when:**

- [x] A complex request produces a full structured report (run with documents; live web results still open).
- [x] Every citation matches a source that was really retrieved. Python checks each quote.
- [x] Tools still pass through the same registry, policy and audit log.

### Voice control (added on request)

**Goal:** a hands-free assistant that acts on the computer.

**Build:** wake word, local speech recognition, spoken answers, clear commands that skip the LLM, apps, files, music, typing, reminders, notes, "Did you mean ...?", and starting with Windows. See [VOICE_CONTROL.md](VOICE_CONTROL.md).

**Done when:**

- [x] It keeps listening after a command.
- [x] Clear commands work without the LLM.
- [ ] The voice test is repeated with the latest listening fixes.
- [ ] Starting with Windows is confirmed with a real sign-in.

### Phase 8: Backend and frontend

**Goal:** a usable application.

**Build:**

- FastAPI endpoints for chat, research, progress, approval, history, documents and settings.
- A Streamlit interface that uses only those endpoints.

**Learn:** REST, status codes, validation, separating frontend from backend.

**Test:** valid and invalid requests, wrong file type, backend stopped, full journey from upload to cited answer.

**Done when:**

- [x] The user can chat, upload, request research, see progress, view sources and reopen old conversations.
- [x] The agent still runs from the terminal without the UI.

**Note:** the app is for local use. Putting it online would first need login and per-user data separation.

### Phase 9: Testing and evaluation

**Goal:** measure how well the agent works.

**Measure:** task completion, tool choice, tool reliability, retrieval quality, citation correctness, answer quality, failure recovery, time and tokens.

**Build:** a fixed set of evaluation questions, end-to-end tests, and the security test suite from section 9.

**Done when:**

- [x] Results are recorded with the model name and date.
- [x] Each security scenario is recorded as vulnerable or resisted, with evidence.
- [x] Weak results are documented, not hidden.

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
| Human approval: web searches after private text was read, and closing apps, typing, screenshots or locking when the model chose it | 4, Voice |
| Voice cannot click, delete files, send messages, pay or run system commands | Voice |
| The web page works only on this computer, refuses other websites, and loads no images from answers | 8 |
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

| File | About |
|---|---|
| README.md | Short introduction and commands |
| INSTALLATION_GUIDE.md | Setup and common errors |
| PROJECT_OVERVIEW.md | This file: plan and progress |
| AGENT_WORKFLOW.md | How a request is handled |
| VOICE_CONTROL.md | Voice commands |
| WEB_APP.md | Web page and its endpoints |
| EVALUATION.md | Quality and security results |
| RAG_ARCHITECTURE.md | Document search |
| MEMORY_DESIGN.md, DATABASE_DESIGN.md | Saved chats and databases |

The first plan listed eight more files. They were not written, because their content is already in the files above.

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
| `qwen2.5:3b` is a small model | Weak planning, tool choice and reports. In a small test it searched old chats in only 1 of 6 tries | Python does the parts that must be right. A stronger model has not been compared yet |
| No dedicated graphics card | Local replies can be slow | Short contexts, and clear commands skip the model |
| Python 3.14 is recent | A library may conflict | Main libraries have compatible builds, but the combined install is checked phase by phase |
| Windows Application Control blocks some libraries | Chroma, LangGraph and faster-whisper cannot run. FastAPI and Streamlit were tested and can | Test each library before building on it, and use an alternative if blocked |
| Search credits are limited | Research stops when they run out | Saved results in tests, limits on searches |
| Web sources can be wrong | Incorrect findings | Compare sources and state limitations |
| Prompt injection | Agent may be misled | Actions are controlled, but a planted text can control the answer, see EVALUATION.md |

## 13. Definition of finished

- [x] The agent completes a research request and produces a cited report (from documents).
- [x] The agent engine can be tested without the UI.
- [x] Documents, calculator, memory and RAG all work.
- [ ] Web search is confirmed with live results.
- [ ] Voice control is confirmed with the voice test.
- [x] Backend and frontend run locally.
- [x] Tests pass and evaluation results are recorded.
- [x] Documentation matches the real code (checked 2026-12-29).
- [ ] You can explain, debug and extend every part.
