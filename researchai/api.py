"""The backend: lets the web page use the agent.

python -m researchai.api starts the backend and the web page. Ctrl+C stops both.

Only for this computer. It has no login, and the agent can open apps and type.
"""

import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import traceback
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from researchai.agent.executor import MAX_REQUEST_CHARACTERS, Answer
from researchai.agent.policy import ToolExecutionContext
from researchai.clarify import Clarifier
from researchai.config import (
    CORRECTIONS_FILE,
    DATA_DIR,
    INDEX_FILE,
    MEMORY_FILE,
    REMINDERS_FILE,
    UPLOADS_DIR,
    ConfigError,
    Settings,
    load_settings,
)
from researchai.documents import (
    MAX_FILE_BYTES,
    SUPPORTED_TYPES,
    DocumentError,
    list_documents,
)
from researchai.llm import LLMClient, LLMError
from researchai.main import (
    MAX_TOPIC_CHARACTERS,
    RESEARCH,
    SYSTEM_PROMPT,
    do_research,
    do_steps,
    make_agent,
    update_documents,
)
from researchai.memory import ConversationStore
from researchai.rag import DocumentIndex
from researchai.reminders import ReminderStore
from researchai.research import ResearchWorkflow

PORT = 8000
OWN_ADDRESSES = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
ANSWER_SECONDS = 120  # without an answer to a yes/no question, it counts as no
FILE_NAME = re.compile(r'[^<>:"/\\|?*\x00-\x1f]{1,150}')


class Question(BaseModel):
    conversation_id: int | None = None
    documents: list[str] = Field([], max_length=100)  # empty means every document


class ChatRequest(Question):
    text: str = Field(min_length=1, max_length=MAX_REQUEST_CHARACTERS, pattern=r"\S")


class ResearchRequest(Question):
    topic: str = Field(min_length=3, max_length=MAX_TOPIC_CHARACTERS, pattern=r"\S")


class Approval(BaseModel):
    allow: bool


class Job:
    """One request being worked on. The page asks for its state until it is finished."""

    def __init__(self) -> None:
        self.id = uuid.uuid4().hex
        self.status = "running"  # then "done" or "failed"
        self.progress: list[str] = []
        self.question: str | None = None
        self.answer = ""
        self.sources: list[str] = []
        self.conversation_id: int | None = None
        self._allowed = False
        self._answered = threading.Event()

    def ask(self, question: str) -> bool:
        """Show a yes/no question on the page and wait for the answer."""
        self._allowed = False
        self._answered.clear()
        self.question = question
        self._answered.wait(ANSWER_SECONDS)
        self.question = None
        return self._allowed

    def reply(self, allow: bool) -> None:
        self._allowed = allow
        self._answered.set()

    def state(self) -> dict:
        return {key: value for key, value in vars(self).items() if not key.startswith("_")}


def create_app(
    settings: Settings, llm: LLMClient, store: ConversationStore, index: DocumentIndex, reminders: ReminderStore
) -> FastAPI:
    app = FastAPI(title="ResearchAI")
    # A website must not reach this server by pointing its own address at this computer.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    start_lock = threading.Lock()
    current: list[Job] = []  # shortcut: one user and one request at a time; use a queue for more users

    @app.middleware("http")
    async def refuse_other_websites(request: Request, call_next):
        # Browsers add "origin" when a page sends something. Our own page does not call from the browser.
        if request.headers.get("origin", f"http://127.0.0.1:{PORT}") not in OWN_ADDRESSES:
            return JSONResponse({"detail": "Requests from other websites are not allowed."}, 403)
        return await call_next(request)

    def work(job: Job, text: str, topic: str | None, documents: list[str]) -> None:
        try:
            update_documents(index, job.progress.append)
            saved = store.load(job.conversation_id) if job.conversation_id is not None else []
            history = [{"role": "system", "content": SYSTEM_PROMPT}, *saved]
            unsaved = len(history)

            def ask_human(context: ToolExecutionContext) -> bool:
                return job.ask(
                    f"The agent wants to use {context.tool_name} with {context.arguments}. "
                    "Private text may have been read, so check that this contains nothing private."
                )

            agent = make_agent(
                settings, llm, store, index, history, reminders, ask_human, job.progress.append, documents
            )
            if topic:
                do_research(ResearchWorkflow(llm, agent, job.progress.append), history, text, topic)
                answer = Answer(history[-1]["content"])  # the report lists its own sources
            else:
                answer = do_steps(agent, history, text, Clarifier(CORRECTIONS_FILE, job.ask))
            job.answer, job.sources = answer.text, answer.sources
            if len(history) > unsaved:
                try:
                    job.conversation_id = store.save(job.conversation_id, history[unsaved:])
                except sqlite3.Error as error:
                    job.progress.append(f"Warning: this could not be saved: {error}")
            job.status = "done"
        except LLMError as error:
            job.answer, job.status = str(error), "failed"
        except Exception:  # the page must not wait forever
            traceback.print_exc()
            job.answer, job.status = "Something went wrong. The backend window shows the details.", "failed"

    def refuse_if_busy() -> None:
        if current and current[0].status == "running":
            raise HTTPException(409, "The agent is still working on the last request.")

    def start(text: str, topic: str | None, question: Question) -> dict:
        if question.conversation_id is not None and not store.load(question.conversation_id):
            raise HTTPException(404, "This conversation does not exist.")
        if not set(question.documents) <= list_documents(UPLOADS_DIR).keys():
            raise HTTPException(404, "A chosen document does not exist any more.")
        job = Job()
        job.conversation_id = question.conversation_id
        with start_lock:
            refuse_if_busy()
            current[:] = [job]
        threading.Thread(target=work, args=(job, text, topic, question.documents), daemon=True).start()
        return {"job_id": job.id}

    def find(job_id: str) -> Job:
        if not current or current[0].id != job_id:
            raise HTTPException(404, "This request does not exist any more.")
        return current[0]

    @app.post("/chat", status_code=202)
    def chat(body: ChatRequest) -> dict:
        text = body.text.strip()
        research = RESEARCH.fullmatch(text)
        return start(text, research[1][:MAX_TOPIC_CHARACTERS] if research else None, body)

    @app.post("/research", status_code=202)
    def research(body: ResearchRequest) -> dict:
        topic = body.topic.strip()
        return start(f"research {topic}", topic, body)

    @app.get("/jobs/{job_id}")
    def job_state(job_id: str) -> dict:
        return find(job_id).state()

    @app.post("/jobs/{job_id}/approval")
    def approve(job_id: str, body: Approval) -> dict:
        job = find(job_id)
        if job.question is None:
            raise HTTPException(409, "There is no open question.")
        job.reply(body.allow)
        return {}

    @app.get("/conversations")
    def conversations() -> list[dict]:
        return [{"id": number, "title": title, "updated_at": time} for number, title, time in store.recent(200)]

    @app.get("/conversations/{conversation_id}")
    def conversation(conversation_id: int) -> list[dict]:
        messages = store.load(conversation_id)
        if not messages:
            raise HTTPException(404, "This conversation does not exist.")
        return [
            {"role": message["role"], "content": message["content"]}
            for message in messages
            if message["role"] in ("user", "assistant") and message["content"]
        ]

    @app.get("/documents")
    def documents() -> list[dict]:
        found = []
        for name, path in list_documents(UPLOADS_DIR).items():
            status, reason = index.status(path)
            found.append({"name": name, "bytes": path.stat().st_size, "status": status, "reason": reason})
        return found

    @app.delete("/documents/{name}")
    def remove(name: str) -> dict:
        # Choosing from the real file list means that no other file can ever be deleted.
        path = list_documents(UPLOADS_DIR).get(name)
        if path is None:
            raise HTTPException(404, "This document does not exist.")
        with start_lock:  # a running request may be reading it
            refuse_if_busy()
            try:
                path.unlink()
            except OSError as error:
                raise HTTPException(409, "Another program is using this file.") from error
            index.remove(name)
        return {}

    @app.get("/settings")
    def show_settings() -> dict:
        return {  # never the key itself
            "model": settings.model,
            "own_search_key": bool(settings.tavily_api_key),
            "data_folder": str(DATA_DIR),
        }

    @app.put("/documents/{name}", status_code=201)
    async def upload(name: str, request: Request) -> dict:
        if not FILE_NAME.fullmatch(name) or name.startswith("."):
            raise HTTPException(400, "This file name is not allowed.")
        if Path(name).suffix.lower() not in SUPPORTED_TYPES:
            raise HTTPException(415, f"Only {', '.join(sorted(SUPPORTED_TYPES))} files can be read.")
        data = bytearray()
        async for part in request.stream():
            data += part
            if len(data) > MAX_FILE_BYTES:  # stop at once, so a huge file cannot fill the memory
                raise HTTPException(413, f"The limit is {MAX_FILE_BYTES // 1_000_000} MB.")
        with tempfile.TemporaryDirectory() as folder:  # check it before it joins the documents
            trial = Path(folder, f"file{Path(name).suffix.lower()}")
            trial.write_bytes(data)
            try:
                copy = index.same_text(trial, UPLOADS_DIR)
            except DocumentError as error:
                raise HTTPException(422, str(error).replace(trial.name, name)) from error
        if copy:
            raise HTTPException(409, f"This has the same text as {copy}. Tick that one in the library instead.")
        target = UPLOADS_DIR / name
        try:
            file = open(target, "xb")  # "x" never overwrites
        except FileExistsError as error:
            raise HTTPException(409, "A document with this name already exists.") from error
        try:
            with file:
                file.write(data)
        except OSError as error:
            target.unlink(missing_ok=True)  # half a document must not answer questions
            raise HTTPException(507, "The file could not be saved. Is the disk full?") from error
        return {"name": name}

    return app


def main() -> int:
    try:
        settings = load_settings()
    except ConfigError as error:
        print(error)
        return 1
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    llm = LLMClient(settings)
    app = create_app(
        settings,
        llm,
        ConversationStore(MEMORY_FILE),
        DocumentIndex(INDEX_FILE, llm.embed),
        ReminderStore(REMINDERS_FILE),
    )
    print("Starting. Your browser opens in a few seconds. Press Ctrl+C here to stop.")
    page = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "frontend/app.py"], cwd=DATA_DIR.parent)
    try:
        uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
    finally:
        page.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
