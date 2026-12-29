# Web App

In the project folder, with the environment active:

```powershell
python -m researchai.api
```

This starts two programs that work together, and your browser opens http://127.0.0.1:8501. Press `Ctrl+C` in the window to stop both.

## How it works

```mermaid
flowchart LR
    A[Browser] --> B[Streamlit page, port 8501]
    B -->|HTTP requests| C[FastAPI backend, port 8000]
    C --> D[The same agent, tools and policy]
```

The page contains no agent logic. An answer can take minutes, so the backend replies at once with a job number, and the page asks for the job's state until it is finished.

## What is on the page

| Part | What it does |
|---|---|
| Sidebar | New chat, document library, search in chat titles, recent chats, settings. The arrow at the top hides it |
| Chat or Research report | Choose above the message box what your next message starts |
| `+` in the message box | Adds a file and asks only about that file. `x Only name` returns to all documents |
| Document library | Add (also by dragging), see the status, choose and delete documents |
| Steps | Only stages the backend really reported. A failed stage is marked as failed |
| Report | Contents, checked quotes, sources and a Markdown download |
| Settings | Shows the model, web search and data folder. To change them, edit `.env` and start again |

A document is **Ready** (can be searched), **Prepared with your next question**, or **Cannot be searched**, with the reason.

## Files of the page

| File in `frontend/` | Purpose |
|---|---|
| `app.py` | Start page, messages, message box, following a running request |
| `sidebar.py`, `library.py` | Sidebar and settings, document library |
| `progress.py`, `report.py` | Turn progress lines into stages, and report text into a document |
| `backend.py` | Calls the backend and shows its text safely |
| `copy_button.py` | The copy button |
| `style.css`, `logo.svg`, `icon.svg` | What the theme cannot do, and the logo |

Colours, fonts and corners are in `.streamlit/config.toml`.

## Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /chat`, `POST /research` | Start a request, returns `job_id` (202). `documents` limits it to those files; empty means all |
| `GET /jobs/{id}` | Progress, open question, answer and sources |
| `POST /jobs/{id}/approval` | Answer a yes/no question |
| `GET /conversations`, `GET /conversations/{id}` | Old chats |
| `GET /documents` | Name, size and status of each document |
| `PUT /documents/{name}`, `DELETE /documents/{name}` | Add or delete a document |
| `GET /settings` | Model, web search type and data folder, never the key |

Try them at http://127.0.0.1:8000/docs while the backend runs.

| Status code | Meaning here |
|---|---|
| 404 | The chat, job or document does not exist |
| 409 | Still working on the last request, the file name is taken, or the same text is already there |
| 413, 415, 422 | File too large, wrong type, or not readable |
| 507 | The file could not be saved, for example because the disk is full |
| 403 | The request came from another website |

## Safety

- Both programs only listen on this computer (`127.0.0.1`), and requests from other websites are refused.
- **There is no login, and the agent can open apps and type. Never put it online.**
- Deleting only works for files in the documents list, asks first, and cannot be undone.
- Images in answers are not loaded, because an image address could send private text to a website.

## Limits

- One request at a time. After refreshing the page during a request, reopen the chat when it is finished.
- Choosing documents limits document search and reading. Earlier messages in the same chat stay known.
- Chat search looks at the titles of the 200 newest chats.
- Reminders set here are only announced while Jarvis or the typed version is running.
- Sources are shown for new answers, not in reopened chats. Research reports always contain theirs.
