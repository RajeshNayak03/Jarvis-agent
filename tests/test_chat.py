"""Chat, LLM client and settings tests. They use a fake model, so Ollama does not need to be running."""

import sqlite3
from types import SimpleNamespace

import httpx
import ollama
import pytest
from fakes import FakeLLM

from researchai.agent.audit import AuditLogger
from researchai.agent.executor import AgentExecutor
from researchai.agent.policy import DefaultPolicy
from researchai.config import ConfigError, Settings, load_settings
from researchai.llm import LLMClient, LLMError, LLMReply, ToolCall
from researchai.main import chat_loop, choose_conversation
from researchai.memory import ConversationStore
from researchai.tools.calculator import calculator
from researchai.tools.registry import ToolRegistry


@pytest.fixture
def make_agent(tmp_path):
    return lambda llm: AgentExecutor(
        llm, ToolRegistry(calculator), DefaultPolicy(), AuditLogger(tmp_path / "a.jsonl", "t")
    )


@pytest.fixture
def store(tmp_path):
    return ConversationStore(tmp_path / "memory.db")


def type_in(monkeypatch, *lines):
    """Pretend the user types these lines."""
    remaining = iter(lines)
    monkeypatch.setattr("builtins.input", lambda _prompt: next(remaining))


def test_earlier_messages_are_sent_again(monkeypatch, make_agent, store):
    type_in(monkeypatch, "My name is Rajesh", "What is my name?", "exit")
    llm = FakeLLM("Hello Rajesh!", "Rajesh")
    chat_loop(make_agent(llm), store, None)
    assert [m["role"] for m in llm.received[1]] == ["system", "user", "assistant", "user"]
    assert [m["content"] for m in llm.received[1][1:]] == [
        "My name is Rajesh",
        "Hello Rajesh!",
        "What is my name?",
    ]


def test_empty_input_is_not_sent(monkeypatch, capsys, make_agent, store):
    type_in(monkeypatch, "", "   ", "EXIT")
    llm = FakeLLM()
    chat_loop(make_agent(llm), store, None)
    assert llm.received == []
    assert "Please type a question" in capsys.readouterr().out


def test_chat_continues_after_an_error(monkeypatch, capsys, make_agent, store):
    type_in(monkeypatch, "lost question", "second question", "exit")
    llm = FakeLLM(LLMError("Ollama is off"), "answer")
    chat_loop(make_agent(llm), store, None)
    assert "Ollama is off" in capsys.readouterr().out
    assert [m["content"] for m in llm.received[1][1:]] == ["second question"]


@pytest.mark.parametrize(
    ("problem", "expected"),
    [
        (ConnectionError(), "Cannot reach Ollama"),
        (ollama.ResponseError("model 'x' not found", 404), "not found"),
        (httpx.ReadTimeout("slow"), "took longer"),
        (httpx.RemoteProtocolError("dropped"), "connection to Ollama failed"),
    ],
)
def test_provider_problems_become_clear_errors(monkeypatch, problem, expected):
    def fail(*_args, **_kwargs):
        raise problem

    monkeypatch.setattr(ollama.Client, "chat", fail)
    with pytest.raises(LLMError, match=expected):
        LLMClient(Settings("http://localhost:11434", "x")).chat([], [])


@pytest.mark.parametrize("requested", [None, {"expression": "1 + 1"}])
def test_library_reply_is_converted(monkeypatch, requested):
    calls = requested and [
        SimpleNamespace(function=SimpleNamespace(name="calculator", arguments=requested))
    ]
    reply = SimpleNamespace(message=SimpleNamespace(content="hi", tool_calls=calls))
    monkeypatch.setattr(ollama.Client, "chat", lambda *_args, **_kwargs: reply)
    expected = [ToolCall("calculator", requested)] if requested else []
    client = LLMClient(Settings("http://localhost:11434", "x"))
    assert client.chat([], []) == LLMReply("hi", expected)


@pytest.mark.parametrize("name", ["OLLAMA_HOST", "LLM_MODEL"])
def test_missing_setting_is_reported(monkeypatch, name):
    monkeypatch.setattr("researchai.config.load_dotenv", lambda **_options: None)
    monkeypatch.setenv("OLLAMA_HOST", "http://localhost:11434")
    monkeypatch.setenv("LLM_MODEL", "x")
    monkeypatch.setenv(name, "")
    with pytest.raises(ConfigError, match="Missing settings"):
        load_settings()


def test_conversation_continues_after_restart(monkeypatch, make_agent, store):
    type_in(monkeypatch, "My name is Rajesh", "exit")
    chat_loop(make_agent(FakeLLM("Hello Rajesh!")), store, None)

    reopened = ConversationStore(store.path)
    type_in(monkeypatch, "1", "What is my name?", "exit")
    llm = FakeLLM("Rajesh")
    chat_loop(make_agent(llm), reopened, choose_conversation(reopened))
    assert [m["content"] for m in llm.received[0][1:]] == [
        "My name is Rajesh",
        "Hello Rajesh!",
        "What is my name?",
    ]
    assert len(reopened.recent()) == 1
    assert len(reopened.load(1)) == 4


def test_choosing_a_conversation(monkeypatch, capsys, store):
    assert choose_conversation(store) is None  # nothing saved, so no question
    store.save(None, [{"role": "user", "content": "old"}])
    store.save(None, [{"role": "user", "content": "new"}])
    type_in(monkeypatch, "9", "abc", "2")
    assert choose_conversation(store) == 1
    assert capsys.readouterr().out.count("Please type a number") == 2
    type_in(monkeypatch, "")
    assert choose_conversation(store) is None


def test_failed_save_warns_and_is_retried(monkeypatch, capsys, make_agent, store):
    real_save, failures = store.save, [sqlite3.OperationalError("disk full")]

    def save(*args):
        if failures:
            raise failures.pop()
        return real_save(*args)

    monkeypatch.setattr(store, "save", save)
    type_in(monkeypatch, "one", "two", "exit")
    chat_loop(make_agent(FakeLLM("1", "2")), store, None)
    assert "could not be saved: disk full" in capsys.readouterr().out
    assert [m["content"] for m in store.load(1)] == ["one", "1", "two", "2"]


def test_embedding_marks_questions_and_passages(monkeypatch):
    sent = []

    def embed(_self, model, input):
        sent.extend(input)
        return SimpleNamespace(embeddings=[[1.0]] * len(input))

    monkeypatch.setattr(ollama.Client, "embed", embed)
    client = LLMClient(Settings("http://localhost:11434", "x"))
    assert client.embed(["a", "b"]) == [[1.0], [1.0]]
    client.embed(["c"], query=True)
    assert sent == ["search_document: a", "search_document: b", "search_query: c"]
