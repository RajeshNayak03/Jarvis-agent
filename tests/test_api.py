"""The backend and the web page, with a fake LLM. No server or browser is started."""

import sys
import time
from pathlib import Path

import httpx
import pytest
from fakes import FakeEmbedder, FakeLLM, asks_for
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from researchai import api, main
from researchai.config import Settings
from researchai.llm import LLMError
from researchai.memory import ConversationStore
from researchai.rag import DocumentIndex
from researchai.reminders import ReminderStore

PAGE = Path(__file__).parent.parent / "frontend" / "app.py"
sys.path.append(str(PAGE.parent))  # "streamlit run" does this for the real page


@pytest.fixture
def make(tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    for module in (api, main):
        monkeypatch.setattr(module, "UPLOADS_DIR", uploads)
    monkeypatch.setattr(main, "AUDIT_FILE", tmp_path / "audit.jsonl")
    monkeypatch.setattr(main, "NOTES_DIR", tmp_path / "notes")
    monkeypatch.setattr(api, "CORRECTIONS_FILE", tmp_path / "corrections.json")

    def make(llm=None):
        store = ConversationStore(tmp_path / "memory.db")
        index = DocumentIndex(tmp_path / "documents.db", FakeEmbedder())
        reminders = ReminderStore(tmp_path / "reminders.db")
        app = api.create_app(Settings("x", "x"), llm or FakeLLM(), store, index, reminders)
        return TestClient(app, base_url="http://127.0.0.1:8000")

    return make


def wait(client, job_id, until=lambda job: job["status"] != "running"):
    for _ in range(200):
        job = client.get(f"/jobs/{job_id}").json()
        if until(job):
            return job
        time.sleep(0.02)
    pytest.fail(f"never finished: {job}")


def chat(client, text, **more):
    return wait(client, client.post("/chat", json={"text": text, **more}).json()["job_id"])


def test_chat_is_saved_and_can_be_continued(make):
    llm = FakeLLM("Hello Rajesh!", "Rajesh.")
    client = make(llm)
    first = chat(client, "My name is Rajesh")
    assert (first["status"], first["answer"]) == ("done", "Hello Rajesh!")
    second = chat(client, "What is my name?", conversation_id=first["conversation_id"])
    assert second["conversation_id"] == first["conversation_id"]
    assert "My name is Rajesh" in str(llm.received[1])
    [saved] = client.get("/conversations").json()
    messages = client.get(f"/conversations/{saved['id']}").json()
    assert [m["content"] for m in messages] == ["My name is Rajesh", "Hello Rajesh!", "What is my name?", "Rajesh."]


def test_direct_command_shows_progress(make):
    job = chat(make(), "what is 15 percent of 640")
    assert job["answer"] == "96"
    assert "calculator" in job["progress"][0]


@pytest.mark.parametrize("body", [{}, {"text": ""}, {"text": "  "}, {"text": "x" * 4001}, {"text": "x", "conversation_id": "a"}])
def test_invalid_chat_is_refused(make, body):
    assert make().post("/chat", json=body).status_code == 422


def test_unknown_things_are_404(make):
    client = make()
    assert client.post("/chat", json={"text": "x", "conversation_id": 9}).status_code == 404
    assert client.get("/conversations/9").status_code == 404
    assert client.get("/jobs/x").status_code == 404


@pytest.mark.parametrize(("allow", "expected"), [(True, True), (False, False)])
def test_model_needs_a_yes_on_the_page(make, monkeypatch, allow, expected):
    locked = []
    monkeypatch.setattr("researchai.tools.computer.user32", type("Fake", (), {"LockWorkStation": lambda _: locked.append(1) or 1})())
    client = make(FakeLLM(asks_for("lock_computer"), "Finished."))
    job_id = client.post("/chat", json={"text": "I am leaving my desk"}).json()["job_id"]
    question = wait(client, job_id, lambda job: job["question"])["question"]
    assert "lock_computer" in question
    assert client.post("/chat", json={"text": "x"}).status_code == 409  # still busy
    client.post(f"/jobs/{job_id}/approval", json={"allow": allow})
    assert wait(client, job_id)["answer"] == "Finished."
    assert bool(locked) is expected
    assert client.post(f"/jobs/{job_id}/approval", json={"allow": True}).status_code == 409


def test_no_answer_counts_as_no(monkeypatch):
    monkeypatch.setattr(api, "ANSWER_SECONDS", 0.01)
    assert api.Job().ask("Allow it?") is False


def test_problems_end_the_job(make):
    class Broken(FakeLLM):
        def __init__(self, error):
            super().__init__()
            self.error = error

        def chat(self, messages, tools):
            raise self.error

    assert chat(make(Broken(LLMError("Ollama is not running."))), "Hi")["answer"] == "Ollama is not running."
    job = chat(make(Broken(ValueError("secret detail"))), "Hi")
    assert job["status"] == "failed" and "secret" not in job["answer"]


@pytest.mark.parametrize(
    ("name", "data", "status"),
    [
        ("notes.txt", b"hello", 201),
        ("program.exe", b"hello", 415),
        ("empty.txt", b"", 422),
        ("broken.pdf", b"not a pdf", 422),
        ("big.txt", b"x" * 10_000_001, 413),
        ("..%5Cevil.txt", b"x", 400),
        ("a.exe%3A.txt", b"x", 400),
        ("..%2Fevil.txt", b"x", 404),
    ],
)
def test_uploads_are_checked(make, name, data, status):
    client = make()
    assert client.put(f"/documents/{name}", content=data).status_code == status
    names = [document["name"] for document in client.get("/documents").json()]
    assert names == (["notes.txt"] if status == 201 else [])
    assert len(list(api.UPLOADS_DIR.parent.rglob("*.txt"))) == (status == 201)


def test_upload_never_overwrites(make):
    client = make()
    client.put("/documents/a.txt", content=b"first")
    assert client.put("/documents/a.txt", content=b"second").status_code == 409
    assert (api.UPLOADS_DIR / "a.txt").read_bytes() == b"first"


def test_document_status_choice_and_removal(make):
    client = make(FakeLLM("14 days."))
    for name, text in (("new.txt", b"Refund within 14 days"), ("old.txt", b"Refund within 7 days")):
        client.put(f"/documents/{name}", content=text)
    assert client.get("/documents").json()[0] == {"name": "new.txt", "bytes": 21, "status": "waiting", "reason": ""}
    job = chat(client, "Tell me about the refund", documents=["new.txt"])
    assert job["sources"] == ["new.txt"]
    assert any(line.startswith("[documents]") for line in job["progress"])
    assert {document["status"] for document in client.get("/documents").json()} == {"ready"}
    assert client.post("/chat", json={"text": "x", "documents": ["gone.txt"]}).status_code == 404

    assert client.delete("/documents/old.txt").status_code == 200
    assert not (api.UPLOADS_DIR / "old.txt").exists()
    assert [document["name"] for document in client.get("/documents").json()] == ["new.txt"]


def test_only_documents_can_be_removed(make, tmp_path):
    client = make()
    for path in (tmp_path / "secret.txt", api.UPLOADS_DIR / "program.exe"):
        path.write_text("keep")
    for name in ("..%5Csecret.txt", "..%2Fsecret.txt", "program.exe", "missing.txt"):
        assert client.delete(f"/documents/{name}").status_code == 404
    assert (tmp_path / "secret.txt").exists() and (api.UPLOADS_DIR / "program.exe").exists()


def test_documents_cannot_be_removed_during_a_request(make):
    client = make(FakeLLM(asks_for("lock_computer"), "Finished."))
    client.put("/documents/a.txt", content=b"Refund")
    job_id = client.post("/chat", json={"text": "I am leaving my desk"}).json()["job_id"]
    wait(client, job_id, lambda job: job["question"])
    assert client.delete("/documents/a.txt").status_code == 409
    client.post(f"/jobs/{job_id}/approval", json={"allow": False})
    wait(client, job_id)


def test_settings_never_contain_the_key(make, tmp_path):
    client = TestClient(
        api.create_app(Settings("x", "model", "tvly-DUMMY"), FakeLLM(), None, None, None),
        base_url="http://127.0.0.1:8000",
    )
    reply = client.get("/settings")
    assert reply.json()["own_search_key"] is True and "DUMMY" not in reply.text


def test_other_websites_are_refused(make):
    client = make()
    assert client.post("/chat", json={"text": "x"}, headers={"origin": "https://evil.com"}).status_code == 403
    assert client.get("/conversations", headers={"host": "evil.com"}).status_code == 400
    assert client.post("/chat", content='{"text": "x"}', headers={"content-type": "text/plain"}).status_code == 422


@pytest.fixture
def page(monkeypatch):
    def page(client):
        def request(method, url, timeout=None, **options):
            return client.request(method, url.removeprefix("http://127.0.0.1:8000"), **options)

        monkeypatch.setattr(httpx, "request", request)
        return AppTest.from_file(PAGE, default_timeout=20).run()

    return page


def finish(app):
    for _ in range(200):
        if not app.session_state["job"]:
            return
        time.sleep(0.02)
        app.run()
    pytest.fail("the page never finished")


def shown(app):
    return [item.value for item in app.main.markdown]


def test_page_chats_and_reopens_a_chat(make, page):
    app = page(make(FakeLLM("Hi! ![x](https://evil.com/?q=secret)")))
    assert not app.exception, app.exception
    app.chat_input[0].set_value("Hello").run()
    finish(app)
    assert not app.exception, app.exception
    assert "Hello" in shown(app)
    assert "Hi! !\\[x](https://evil.com/?q=secret)" in shown(app)  # images are never loaded
    app.button(key="new").click().run()
    assert "Hello" not in shown(app)
    app.text_input(key="search").set_value("nothing like this").run()
    with pytest.raises(KeyError):
        app.button(key="chat1")
    app.text_input(key="search").set_value("hell").run()
    app.button(key="chat1").click().run()
    assert "Hello" in shown(app)


def test_page_example_and_real_steps(make, page):
    app = page(make())
    app.button(key="example0").click().run()
    finish(app)
    assert not app.exception, app.exception
    assert "13382.9" in "".join(shown(app))
    assert any("→ 13382.9" in item.value for item in app.text)


def test_page_never_loads_images_in_an_imitated_report(make, page):
    image = "![x](https://evil.com/?q=secret)"
    mark = "## Executive summary (written by the model, not checked)"
    app = page(make(FakeLLM(f"# {image}\n{image}\n\n{mark}\n\n{image}\n\n## {image}\n\n{image}")))
    app.chat_input[0].set_value("Hello").run()
    finish(app)
    assert not app.exception, app.exception
    assert app.main.header  # it is shown as a report
    for kind in ("markdown", "caption", "header", "subheader"):
        assert not [item.value for item in getattr(app.main, kind) if "![" in item.value], kind


@pytest.mark.parametrize("prepared", [True, False])
def test_page_refuses_a_copy_and_keeps_the_question(make, page, prepared):
    client = make(FakeLLM("Hi."))
    client.put("/documents/a.txt", content=b"Refund within 14 days")
    if prepared:
        chat(client, "Hello there")
    app = page(client)
    app.chat_input[0].upload("b.txt", b"Refund within  14 days\n").set_value("What is the rule?").run()
    assert not app.exception, app.exception
    assert "same text as a" in app.error[0].value
    assert app.chat_input[0].value == "What is the rule?"
    assert app.session_state["chosen"] == [] and not (api.UPLOADS_DIR / "b.txt").exists()


def test_page_keeps_the_text_if_sending_fails(make, page, monkeypatch):
    app = page(make())
    app.segmented_control(key="mode").set_value("Research report").run()
    app.chat_input[0].set_value("AI").run()
    assert "at least 3 characters" in app.error[0].value
    assert app.chat_input[0].value == "AI"

    def refuse(*args, **options):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "request", refuse)
    app.chat_input[0].set_value("A long question").run()
    assert not app.exception, app.exception
    assert any("not running" in item.value for item in app.main.error)
    assert app.chat_input[0].value == "A long question"
    assert not app.session_state["messages"]


def test_failed_save_leaves_no_half_document(make, monkeypatch):
    class FullDisk:
        def __init__(self, *args):
            self.file = open(*args)

        def __enter__(self):
            return self

        def __exit__(self, *error):
            self.file.close()

        def write(self, data):
            self.file.write(data[:5])
            raise OSError("disk full")

    client = make()
    with monkeypatch.context() as patch:
        patch.setattr(api, "open", FullDisk, raising=False)
        assert client.put("/documents/a.txt", content=b"Refund within 14 days").status_code == 507
    assert client.get("/documents").json() == []
    assert client.put("/documents/a.txt", content=b"Refund within 14 days").status_code == 201


def test_page_yes_and_no_buttons(make, page, monkeypatch):
    locked = []
    fake = type("Fake", (), {"LockWorkStation": lambda _: locked.append(1) or 1})()
    monkeypatch.setattr("researchai.tools.computer.user32", fake)
    app = page(make(FakeLLM(asks_for("lock_computer"), "Not locked.", asks_for("lock_computer"), "Locked.")))
    for button, expected in (("answer-No", []), ("answer-Yes", [1])):
        app.chat_input[0].set_value("I am leaving my desk").run()
        for _ in range(100):
            if any(item.key == button for item in app.button):
                break
            time.sleep(0.02)
            app.run()
        app.button(key=button).click().run()
        finish(app)
        assert not app.exception, app.exception
        assert locked == expected


def test_page_attached_file_limits_the_question(make, page):
    client = make(FakeLLM("14 days."))
    client.put("/documents/other.txt", content=b"Refund never")
    app = page(client)
    app.chat_input[0].upload("policy.txt", b"Refund within 14 days").set_value("What is the refund rule?").run()
    finish(app)
    assert not app.exception, app.exception
    assert app.session_state["messages"][-1]["sources"] == ["policy.txt"]
    app.button(key="use-all").click().run()
    assert app.session_state["chosen"] == []


def test_page_keeps_the_text_if_a_file_is_refused(make, page):
    app = page(make())
    app.chat_input[0].upload("broken.pdf", b"not a pdf").set_value("Summarise this").run()
    assert not app.exception, app.exception
    assert "damaged" in app.error[0].value
    assert not app.session_state["messages"]


def test_page_library_adds_chooses_and_removes(make, page):
    app = page(make())
    app.button(key="library").click().run()
    app.file_uploader[0].upload("policy.txt", b"Refund within 14 days").run()
    assert not app.exception, app.exception
    assert "was added" in app.success[0].value
    app.checkbox(key="use-policy.txt").check().run()
    assert app.session_state["chosen"] == ["policy.txt"]
    app.button(key="delete-policy.txt").click().run()
    assert not app.exception, app.exception
    assert not list(api.UPLOADS_DIR.iterdir())
    assert app.session_state["chosen"] == []


def test_stages_are_only_real_ones():
    from progress import stages

    lines = [
        "[research] Planning",
        "[research]   1. How efficient?",
        "[tool] web_search {'query': 'x'} -> Error: Web search is off.",
        "[research] Reading evidence 1 of 1",
    ]
    found = stages(lines, finished=False)
    assert [(stage.label, stage.state) for stage in found] == [
        ("Understanding the question", "complete"),
        ("Searching the web", "error"),
        ("Analysing the evidence", "running"),
    ]
    assert stages([], finished=True) == []
    assert found[1].lines == ["x → Web search is off."]


def test_page_without_backend_explains_itself(monkeypatch):
    def refuse(*args, **options):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "request", refuse)
    app = AppTest.from_file(PAGE, default_timeout=20).run()
    assert not app.exception
    assert "python -m researchai.api" in app.error[0].value


def test_research_returns_the_whole_report(make, page, monkeypatch, tmp_path):
    from researchai.research import Plan, RawFinding, RawFindings, Summary
    from researchai.tools.registry import ToolResult

    monkeypatch.setattr(main, "REPORTS_DIR", tmp_path / "reports")
    evidence = ToolResult("web", ["https://a.com"], ["Solar panels reach 22 percent efficiency."])
    monkeypatch.setattr("researchai.agent.executor.AgentExecutor.run_tool", lambda self, call: evidence)
    replies = [
        Plan(questions=["efficiency?"]),
        RawFindings(findings=[RawFinding(source=1, quote="Solar panels reach 22 percent")]),
        Summary(title="Solar", executive_summary="Efficient.", conclusion="Good."),
    ]
    llm = FakeLLM()
    llm.chat_json = lambda messages, reply_type: replies.pop(0)
    client = make(llm)
    assert client.post("/research", json={"topic": "x"}).status_code == 422
    job = wait(client, client.post("/research", json={"topic": "solar panels"}).json()["job_id"])
    assert job["status"] == "done", job
    assert "Solar panels reach 22 percent" in job["answer"] and "https://a.com" in job["answer"]
    assert any("Planning" in line for line in job["progress"])
    assert client.get(f"/conversations/{job['conversation_id']}").json()[0]["content"] == "research solar panels"

    app = page(client)
    app.button(key="chat1").click().run()  # a saved report looks the same as a new one
    assert not app.exception, app.exception
    assert app.main.header[0].value == "Solar"
    assert "1 checked quote]" in "".join(shown(app))
    assert "<https://a.com>" in "".join(shown(app))
    assert app.download_button[0].label == "Download"
