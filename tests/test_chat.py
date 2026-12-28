"""Chat, LLM client and settings tests. They use a fake model, so Ollama does not need to be running."""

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
from researchai.main import chat_loop
from researchai.tools.calculator import calculator
from researchai.tools.registry import ToolRegistry


@pytest.fixture
def make_agent(tmp_path):
    return lambda llm: AgentExecutor(
        llm, ToolRegistry(calculator), DefaultPolicy(), AuditLogger(tmp_path / "a.jsonl", "t")
    )


def type_in(monkeypatch, *lines):
    """Pretend the user types these lines."""
    remaining = iter(lines)
    monkeypatch.setattr("builtins.input", lambda _prompt: next(remaining))


def test_earlier_messages_are_sent_again(monkeypatch, make_agent):
    type_in(monkeypatch, "My name is Rajesh", "What is my name?", "exit")
    llm = FakeLLM("Hello Rajesh!", "Rajesh")
    chat_loop(make_agent(llm))
    assert [m["role"] for m in llm.received[1]] == ["system", "user", "assistant", "user"]
    assert [m["content"] for m in llm.received[1][1:]] == [
        "My name is Rajesh",
        "Hello Rajesh!",
        "What is my name?",
    ]


def test_empty_input_is_not_sent(monkeypatch, capsys, make_agent):
    type_in(monkeypatch, "", "   ", "EXIT")
    llm = FakeLLM()
    chat_loop(make_agent(llm))
    assert llm.received == []
    assert "Please type a question" in capsys.readouterr().out


def test_chat_continues_after_an_error(monkeypatch, capsys, make_agent):
    type_in(monkeypatch, "lost question", "second question", "exit")
    llm = FakeLLM(LLMError("Ollama is off"), "answer")
    chat_loop(make_agent(llm))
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
