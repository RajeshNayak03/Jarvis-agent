"""Commands, reminders, notes and opening apps. No app or browser is really opened."""

from datetime import datetime, timedelta

import pytest
from fakes import FakeLLM

from researchai.agent.audit import AuditLogger
from researchai.agent.executor import AgentExecutor
from researchai.agent.policy import DefaultPolicy
from researchai.commands import parse_math, split_request
from researchai.llm import ToolCall
from researchai.main import do_steps
from researchai.reminders import ReminderStore, announce_due, parse_when, say_time
from researchai.tools import apps
from researchai.tools.assistant import assistant_tools
from researchai.tools.registry import ToolError, ToolRegistry

NOW = datetime(2026, 12, 28, 16, 0)  # a Monday, 4 PM
APPS = {"Notepad": "np", "Google Chrome": "Chrome", "Word": "w", "WordPad Tools": "wp", "Visual Studio Code": "vs"}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("in 10 minutes", "28 16:10"),
        ("in half an hour", "28 16:30"),
        ("in an hour", "28 17:00"),
        ("at 5:30", "28 17:30"),
        ("at 530", "28 17:30"),
        ("at 5.30 p.m.", "28 17:30"),
        ("at 5 a.m.", "29 05:00"),
        ("at 3", "29 03:00"),
        ("at 12", "29 00:00"),
        ("at 17:45", "28 17:45"),
        ("tomorrow at 9", "29 09:00"),
        ("at 6 tomorrow", "29 18:00"),
        ("at 6 in the morning", "29 06:00"),
        ("at 8 tonight", "28 20:00"),
    ],
)
def test_times(text, expected):
    assert parse_when(text, NOW).strftime("%d %H:%M") == expected


@pytest.mark.parametrize("text", ["", "at 25", "at 5:75", "in the mirror", "soon", "in 99999999999 days"])
def test_not_a_time(text):
    assert parse_when(text, NOW) is None


@pytest.mark.parametrize(
    ("text", "steps"),
    [
        ("Can you please open Notepad?", [("open_app", {"name": "Notepad"})]),
        ("Open, Spotify.", [("open_app", {"name": "Spotify"})]),
        ("open flipkart.com", [("google_search", {"query": "flipkart.com"})]),
        ("Set a timer for ten minutes.", [("add_reminder", {"text": "your timer is finished", "when": "in ten minutes"})]),
        ("Remind me to look in the mirror in 5 minutes", [("add_reminder", {"text": "look in the mirror", "when": "in 5 minutes"})]),
        ("Remind me to call mom tomorrow at 9", [("add_reminder", {"text": "call mom", "when": "tomorrow at 9"})]),
        ("Add milk and eggs to my shopping list", [("add_note", {"text": "milk and eggs", "list_name": "shopping list"})]),
        ("Cancel all reminders", [("cancel_reminder", {"text": "all"})]),
        (
            "Open Notepad and remind me to call Rahul at 530. What is 12% of 900?",
            [("open_app", {"name": "Notepad"}), ("add_reminder", {"text": "call Rahul", "when": "at 530"}), ("calculator", {"expression": "12 / 100 * 900"})],
        ),
        ("My name is Rajesh. What is my name?", ["My name is Rajesh. What is my name?"]),
        ("What is an API and what is a tool?", ["What is an API and what is a tool?"]),
    ],
)
def test_commands(text, steps):
    found = [s if isinstance(s, str) else (s.name, s.arguments) for s in split_request(text, NOW)]
    assert found == steps


@pytest.fixture
def opened(monkeypatch):
    calls = []
    fake = lambda: APPS  # noqa: E731
    fake.cache_clear = lambda: None
    monkeypatch.setattr(apps, "installed_apps", fake)
    monkeypatch.setattr(apps.subprocess, "Popen", calls.append)
    monkeypatch.setattr(apps.webbrowser, "open", calls.append)
    return calls


@pytest.mark.parametrize(
    ("spoken", "app_id"),
    [("notepad", "np"), ("the Notepad app", "np"), ("chrome", "Chrome"), ("word", "w"), ("VS Code", "vs"), ("note pad", "np")],
)
def test_open_app(opened, spoken, app_id):
    apps.open_app(apps.OpenAppArgs(name=spoken))
    assert opened == [["explorer.exe", f"shell:AppsFolder\\{app_id}"]]


def test_websites_and_unknown_apps(opened):
    apps.open_app(apps.OpenAppArgs(name="YouTube"))
    apps.google_search(apps.GoogleSearchArgs(query="tea & cake"))
    assert opened == ["https://www.youtube.com", "https://www.google.com/search?q=tea+%26+cake"]
    for name in ("photoshop", "C:\\Windows\\System32\\cmd.exe", "notepad & del *"):
        with pytest.raises(ToolError, match="could not find"):
            apps.open_app(apps.OpenAppArgs(name=name))
    assert len(opened) == 2


@pytest.fixture
def tools(tmp_path):
    store = ReminderStore(tmp_path / "reminders.db")
    registry = ToolRegistry(*assistant_tools(store, tmp_path / "notes"), apps.open_app_tool, apps.google_search_tool)

    def use(name, **arguments):
        tool, args = registry.prepare(name, arguments)
        return tool.run(args).text

    use.store, use.registry, use.folder = store, registry, tmp_path
    return use


def test_notes_and_lists(tools):
    tools("add_note", text="milk", list_name="shopping list")
    tools("add_note", text="eggs", list_name="Shopping List")
    assert tools("read_notes", list_name="shopping list") == "Your shopping list: milk; eggs."
    assert tools("read_notes") == "Your notes is empty."
    tools("add_note", text="x", list_name="../../evil")
    assert [path.name for path in tools.folder.iterdir()].count("evil.txt") == 0
    assert (tools.folder / "notes" / "list-evil.txt").exists()


def test_reminders_are_listed_and_cancelled(tools):
    assert tools("list_reminders") == "You have no reminders."
    tools("add_reminder", text="call Rahul", when="in 10 minutes")
    tools("add_reminder", text="stretch", when="in 5 minutes")
    assert tools("list_reminders").startswith("stretch, at ")
    assert tools("cancel_reminder", text="rahul") == "Cancelled: call Rahul."
    with pytest.raises(ToolError, match="no reminder like that"):
        tools("cancel_reminder", text="rahul")
    with pytest.raises(ToolError, match="did not understand the time"):
        tools("add_reminder", text="x", when="someday")


def test_due_reminders_are_announced_once(tools):
    said = []
    tools.store.add("now", NOW)
    tools.store.add("later", NOW + timedelta(minutes=5))
    announce_due(tools.store, said.append, NOW)
    announce_due(tools.store, said.append, NOW)
    assert said == ["Reminder: now."]
    announce_due(tools.store, said.append, NOW + timedelta(hours=1))
    assert said[1] == "Reminder: later. This was due at 4:05 PM."


def test_reminder_survives_a_failed_announcement(tools):
    tools.store.add("important", NOW)

    def fail(text):
        raise OSError("no speaker")

    with pytest.raises(OSError):
        announce_due(tools.store, fail, NOW)
    assert len(tools.store.pending()) == 1


def test_say_time():
    assert say_time(NOW + timedelta(days=1), NOW) == "4:00 PM tomorrow"


def make_agent(tools, llm, history=(), ask=lambda context: False):
    audit = AuditLogger(tools.folder / "audit.jsonl", "t")
    return AgentExecutor(llm, tools.registry, DefaultPolicy(history), audit, ask_human=ask)


def test_steps_mix_commands_and_questions(tools, opened):
    history = []
    agent = make_agent(tools, FakeLLM("Shakespeare."))
    reply = do_steps(agent, history, "Open Notepad and what is the time. Who wrote Hamlet?").text
    assert reply.startswith("Opening Notepad. It is ")
    assert reply.endswith("Shakespeare.")
    assert len(opened) == 1


def test_users_own_search_needs_no_approval_but_the_models_does(tools, opened):
    private = [{"role": "tool", "tool_name": "read_notes", "content": "x"}]
    agent = make_agent(tools, FakeLLM(), private)
    call = ToolCall("google_search", {"query": "secret"})
    assert "not allowed" in agent.run_tool(call).text
    assert opened == []
    agent.run_tool(call, by_user=True)
    assert len(opened) == 1


@pytest.mark.parametrize(
    ("text", "expression"),
    [
        ("what is 15 percent of 640", "15 / 100 * 640"),
        ("What is 18.5% of 72,340", "18.5 / 100 * 72340"),
        ("calculate 12 times 8 plus 4", "12 * 8 + 4"),
        ("how much is 100 divided by 7", "100 / 7"),
        ("what is (2 + 3) x 4", "(2 + 3) * 4"),
        ("what is 5", None),
        ("what is 28-12-2026 about", None),
        ("what is windows 11", None),
        ("+91 98765", None),
    ],
)
def test_math(text, expression):
    call = parse_math(text)
    assert (call and call.arguments["expression"]) == expression
