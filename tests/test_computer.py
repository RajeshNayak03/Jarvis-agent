"""Computer actions. Nothing is really closed, typed, opened or locked."""

import os
from pathlib import Path

import pytest

from researchai.agent.policy import Decision, DefaultPolicy, ToolExecutionContext
from researchai.commands import split_request
from researchai.tools import computer
from researchai.tools.registry import ToolError


@pytest.mark.parametrize(
    ("text", "steps"),
    [
        ("Close Notepad.", [("close_app", {"name": "Notepad"})]),
        ("Opened Notepad", [("open_app", {"name": "Notepad"})]),
        ("Closed Notepad", [("close_app", {"name": "Notepad"})]),
        ("Close the Spotify app", [("close_app", {"name": "Spotify"})]),
        ("Type hello everyone", [("type_text", {"text": "hello everyone"})]),
        (
            "Open Notepad and type hello. How are you?",
            [("open_app", {"name": "Notepad"}), ("type_text", {"text": "hello. How are you?", "app": "Notepad"})],
        ),
        ("Take a screenshot", [("take_screenshot", {})]),
        ("Lock my computer", [("lock_computer", {})]),
        ("Open my downloads folder", [("open_file", {"name": "downloads"})]),
        ("Open the resume file", [("open_file", {"name": "resume"})]),
        ("Open Units folder", [("open_file", {"name": "Units", "kind": "folder"})]),
        ("Open the folder called unit 2", [("open_file", {"kind": "folder", "name": "unit 2"})]),
        ("Open the file called budget", [("open_file", {"name": "budget"})]),
        ("Type of clouds in the sky?", ["Type of clouds in the sky?"]),
    ],
)
def test_commands(text, steps):
    assert [s if isinstance(s, str) else (s.name, s.arguments) for s in split_request(text)] == steps


@pytest.mark.parametrize(
    ("app", "title", "program", "expected"),
    [
        ("Notepad", "shopping.txt - Notepad", "notepad", True),
        ("Google Chrome", "News - Google Chrome", "chrome", True),
        ("Spotify", "Artist - Song", "spotify", True),
        ("Calculator", "Calculator", "applicationframehost", True),
        ("Notepad", "Notepad tips - Google Chrome", "chrome", False),
        ("File Explorer", "Program Manager", "explorer", False),
    ],
)
def test_window_belongs_to_app(app, title, program, expected):
    assert computer.belongs_to(app, title, program) is expected


def test_files_and_folders_are_found(tmp_path, monkeypatch):
    monkeypatch.setattr(computer, "search_folders", lambda: [tmp_path])
    for name, age in (("My Resume old.pdf", 100), ("my_resume_new.docx", 10), ("resume.exe", 0), ("resume.bat", 0)):
        (tmp_path / name).write_text("x")
        os.utime(tmp_path / name, (1_000_000 - age, 1_000_000 - age))
    (tmp_path / "college" / "unit").mkdir(parents=True)
    (tmp_path / "unit test results long name.txt").write_text("x")
    assert computer.find_file("resume").name == "my_resume_new.docx"
    assert computer.find_file("my old resume").name == "My Resume old.pdf"
    assert computer.find_file("units").name == "unit"
    assert computer.find_file("unit test", "folder") is None
    assert computer.find_file("..\\") is None


@pytest.mark.parametrize("program", ["windowsterminal", "powershell", "cmd", "code", ""])
def test_never_types_in_a_terminal(monkeypatch, program):
    monkeypatch.setattr(computer, "describe", lambda handle: ("x", program))
    monkeypatch.setattr(computer, "press", lambda text: pytest.fail("typed"))
    with pytest.raises(ToolError, match="terminal|front"):
        computer.type_text(computer.TypeTextArgs(text="del *"))


def test_close_reports_an_app_that_stays_open(monkeypatch):
    monkeypatch.setattr(computer, "windows_of", lambda name: ("Word", [1]))
    monkeypatch.setattr(computer.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(computer, "user32", type("Fake", (), {"PostMessageW": lambda *a: 1})())
    with pytest.raises(ToolError, match="still open"):
        computer.close_app(computer.CloseAppArgs(name="word"))


@pytest.mark.parametrize("tool", ["close_app", "type_text", "take_screenshot", "lock_computer"])
def test_model_needs_permission_but_the_user_does_not(tool):
    policy = DefaultPolicy([])
    assert policy.check(ToolExecutionContext("s", tool, {})) is Decision.ASK_HUMAN
    assert policy.check(ToolExecutionContext("s", tool, {}, by_user=True)) is Decision.ALLOW
