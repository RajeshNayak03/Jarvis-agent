from types import SimpleNamespace

import ollama
import pytest

from researchai.config import Settings
from researchai.llm import BadReplyError, LLMClient, ToolCall
from researchai.main import do_research
from researchai.research import Plan, RawFinding, RawFindings, ResearchWorkflow, Summary
from researchai.tools.registry import ToolResult


class FakeAgent:
    """Returns prepared evidence and records the order of tool calls."""

    def __init__(self, web, documents=None):
        self.web, self.documents, self.calls, self.events = web, documents, [], []
        self.audit = SimpleNamespace(record=lambda event, **details: self.events.append(event))

    def first_step(self, question):
        return ToolCall("search_documents", {"question": question}) if self.documents else None

    def run_tool(self, call):
        self.calls.append(call.name)
        return self.web if call.name == "web_search" else self.documents


class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)

    def chat_json(self, messages, reply_type):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


WEB = ToolResult("web", ["https://a.com"], ["Solar panels reach 22 percent efficiency."])
DOCS = ToolResult("docs", ["notes.pdf, page 1"], ["Our roof has 10 panels."])
GOOD = RawFinding(source=1, quote="solar panels reach 22 percent")
FALSE = RawFinding(source=1, quote="solar panels reach 90 percent")
WRONG_SOURCE = RawFinding(source=2, quote="solar panels reach 22 percent")
SUMMARY = Summary(title="Solar", executive_summary="Panels are efficient.", conclusion="Good.")


def test_report_keeps_only_findings_with_real_quotes():
    llm = FakeLLM(Plan(questions=["efficiency?"]), RawFindings(findings=[GOOD, GOOD, FALSE, WRONG_SOURCE]), SUMMARY)
    report = ResearchWorkflow(llm, FakeAgent(WEB, DOCS)).run("solar")
    assert '"solar panels reach 22 percent" [1]' in report.text
    assert "90 percent" not in report.text and "[2]" not in report.text
    assert report.text.count("solar panels reach 22 percent") == 1
    assert "2 finding(s) were removed" in report.text
    assert "1. https://a.com" in report.text
    assert "2. notes.pdf" not in report.text  # not cited, so not listed
    assert report.used_documents


def test_web_searches_finish_before_documents_are_read():
    llm = FakeLLM(Plan(questions=["one?", "two?"]), RawFindings(findings=[]), RawFindings(findings=[]))
    agent = FakeAgent(WEB, DOCS)
    ResearchWorkflow(llm, agent).run("solar")
    assert agent.calls == ["web_search", "web_search", "search_documents", "search_documents"]


def test_no_evidence_means_no_invented_report():
    llm = FakeLLM(Plan(questions=["one?"]))
    report = ResearchWorkflow(llm, FakeAgent(ToolResult("Error: The search limit is reached."))).run("solar")
    assert "no conclusion can be drawn" in report.text
    assert "The search limit is reached." in report.text
    assert "No evidence was found for: one?" in report.text


def test_bad_model_replies_are_reported_not_fatal():
    bad = BadReplyError("bad")
    report = ResearchWorkflow(FakeLLM(bad, bad), FakeAgent(WEB)).run("solar")
    assert "could not be split" in report.text
    assert "could not analyse: solar" in report.text
    report = ResearchWorkflow(FakeLLM(Plan(questions=["q?!"]), RawFindings(findings=[GOOD]), bad), FakeAgent(WEB)).run("solar")
    assert "solar panels reach 22 percent" in report.text


def test_report_is_saved_and_history_marks_private_text(tmp_path, monkeypatch):
    monkeypatch.setattr("researchai.main.REPORTS_DIR", tmp_path)
    llm = FakeLLM(Plan(questions=["efficiency?"]), RawFindings(findings=[GOOD]), SUMMARY)
    history = []
    spoken = do_research(ResearchWorkflow(llm, FakeAgent(WEB, DOCS)), history, "research solar", "solar")
    assert spoken.startswith("The report is ready. I found 1 matching quotes.")
    assert "Panels are efficient" not in spoken
    [file] = tmp_path.iterdir()
    assert file.name.endswith("-solar.md")
    assert any(message.get("tool_name") == "search_documents" for message in history)


def test_structured_replies_are_checked(monkeypatch):
    replies = ["not json", '{"questions": ["ok?"]}', "x", "x"]
    monkeypatch.setattr(
        ollama.Client,
        "chat",
        lambda *_args, **_kwargs: SimpleNamespace(message=SimpleNamespace(content=replies.pop(0))),
    )
    client = LLMClient(Settings("http://localhost:11434", "x"))
    assert client.chat_json([], Plan) == Plan(questions=["ok?"])
    with pytest.raises(BadReplyError):
        client.chat_json([], Plan)
