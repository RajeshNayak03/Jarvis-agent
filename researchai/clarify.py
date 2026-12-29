"""Asks "Did you mean Notepad?" when an app, file or folder is not found, and remembers the answer."""

import json
from collections.abc import Callable
from pathlib import Path

from researchai.llm import ToolCall
from researchai.suggest import best_match
from researchai.tools.apps import app_names, knows_app
from researchai.tools.computer import find_file, knows_file, user_files

Confirm = Callable[[str], bool]


class Clarifier:
    def __init__(self, file: Path, confirm: Confirm) -> None:
        self.file = file  # what was heard -> what was meant
        self.confirm = confirm

    def clarify(self, call: ToolCall) -> ToolCall | None:
        """Return the call with the intended name, or None if the user said no to the suggestion."""
        if call.name not in ("open_app", "close_app", "open_file"):
            return call
        heard = str(call.arguments["name"]).casefold().strip(" .,!?")
        is_known = knows_file if call.name == "open_file" else knows_app
        if is_known(heard):
            return call
        learned = self._learned()
        key = f"{call.name}: {heard}"
        if key in learned:
            tool, name = learned[key]
            return ToolCall(tool, {**call.arguments, "name": name})

        meant = self._suggest(call.name, heard)
        if meant is None:
            return call  # the tool explains that it was not found
        if not self.confirm(f"Did you mean {meant.arguments['name']}?"):
            return None
        learned[key] = [meant.name, meant.arguments["name"]]
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(learned, indent=2, ensure_ascii=False), encoding="utf-8")
        return ToolCall(meant.name, {**call.arguments, **meant.arguments})

    @staticmethod
    def _suggest(tool: str, heard: str) -> ToolCall | None:
        if tool != "open_file":
            if tool == "open_app" and (file := find_file(heard)):
                return ToolCall("open_file", {"name": file.name})  # "open units" can be a folder
            name = best_match(heard, app_names())
            return ToolCall(tool, {"name": name}) if name else None
        name = best_match(heard, {path.stem for path in user_files()})
        return ToolCall(tool, {"name": name}) if name else None

    def _learned(self) -> dict[str, list[str]]:
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
