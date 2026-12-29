import pytest

from researchai import clarify
from researchai.clarify import Clarifier
from researchai.llm import ToolCall
from researchai.suggest import best_match
from researchai.tools import apps

APPS = ["Notepad", "Google Chrome", "Spotify", "WhatsApp", "Calculator", "Excel", "Paint", "Camera", "Outlook"]


@pytest.mark.parametrize(
    ("heard", "meant"),
    [
        ("node bag", "Notepad"),
        ("no path", "Notepad"),
        ("the pad", "Notepad"),
        ("spatifi", "Spotify"),
        ("spotivian", "Spotify"),
        ("krome", "Google Chrome"),
        ("watts app", "WhatsApp"),
        ("google prozor", "google browser"),
        ("banana", None),
        ("45", None),
        ("", None),
    ],
)
def test_misheard_names(heard, meant):
    assert best_match(heard, [*APPS, "google browser"]) == meant


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr(clarify, "app_names", lambda: APPS)
    monkeypatch.setattr(clarify, "knows_app", lambda name: name.title() in APPS)
    monkeypatch.setattr(clarify, "knows_file", lambda name: name == "resume")
    monkeypatch.setattr(clarify, "find_file", lambda name: tmp_path / "unit" if name == "units" else None)
    monkeypatch.setattr(clarify, "user_files", lambda: [tmp_path / "budget.xlsx"])
    asked = []

    def make(answer=True):
        return Clarifier(tmp_path / "learned.json", lambda question: asked.append(question) or answer), asked

    return make


def test_known_names_and_other_tools_are_not_questioned(make):
    clarifier, asked = make()
    for call in (ToolCall("open_app", {"name": "Notepad."}), ToolCall("clock", {}), ToolCall("open_file", {"name": "resume"})):
        assert clarifier.clarify(call) is call
    assert asked == []


def test_yes_is_remembered(make):
    clarifier, asked = make()
    call = ToolCall("open_app", {"name": "Node bag"})
    assert clarifier.clarify(call) == ToolCall("open_app", {"name": "Notepad"})
    assert make()[0].clarify(call) == ToolCall("open_app", {"name": "Notepad"})
    assert asked == ["Did you mean Notepad?"]


def test_no_does_nothing_and_is_not_remembered(make):
    clarifier, asked = make(answer=False)
    call = ToolCall("close_app", {"name": "node bag"})
    assert clarifier.clarify(call) is None
    assert clarifier.clarify(call) is None
    assert len(asked) == 2


def test_files_and_folders(make):
    clarifier, asked = make()
    assert clarifier.clarify(ToolCall("open_app", {"name": "units"})) == ToolCall("open_file", {"name": "unit"})
    assert clarifier.clarify(ToolCall("open_file", {"name": "bud get"})).arguments["name"] == "budget"
    unknown = ToolCall("open_app", {"name": "banana"})
    assert clarifier.clarify(unknown) is unknown


def test_email_and_browser_are_known(monkeypatch):
    monkeypatch.setattr(apps, "installed_apps", lambda: {"Google Chrome": "c"})
    assert apps.knows_app("email") and apps.knows_app("the browser") and apps.knows_app("calendar")
    assert not apps.knows_app("node bag")
