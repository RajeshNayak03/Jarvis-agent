"""Turns the backend's real progress lines into stages. A stage without a line is never shown."""

import ast
import re
from dataclasses import dataclass, field

STAGES = (  # the first match wins
    (r"\[documents\]", "Preparing documents"),
    (r"\[research\] (Planning|  \d)", "Understanding the question"),
    (r"\[tool\] web_search ", "Searching the web"),
    (r"\[tool\] search_documents ", "Searching your documents"),
    (r"\[research\] Reading", "Analysing the evidence"),
    (r"\[research\] Writing", "Writing the report"),
    (r"\[tool\] ", "Using a tool"),
    (r"", "Note"),
)
STARTING = re.compile(r"\[research\] \w|\[documents\] Preparing ")  # written before the work, not after it
TOOL_LINE = re.compile(r"(\w+) (\{.*\}) -> (?:Error: )?(.*)", re.DOTALL)


@dataclass
class Stage:
    label: str
    lines: list[str] = field(default_factory=list)
    state: str = "complete"


def stages(lines: list[str], finished: bool) -> list[Stage]:
    found: list[Stage] = []
    for line in lines:
        label = next(label for pattern, label in STAGES if re.match(pattern, line))
        if not found or found[-1].label != label:
            found.append(Stage(label))
        found[-1].lines.append(re.sub(r"^\[\w+\]\s*", "", line))
    for stage in found:
        if all(" -> Error: " in line or line.startswith(("Skipped ", "Warning: ")) for line in stage.lines):
            stage.state = "error"
        stage.lines = [readable(line) for line in stage.lines]
    if lines and not finished and STARTING.match(lines[-1]):
        found[-1].state = "running"
    return found


def readable(line: str) -> str:
    """"calculator {'expression': '2+2'} -> 4" becomes "2+2 → 4"."""
    if not (parts := TOOL_LINE.fullmatch(line)):
        return line
    name, arguments, result = parts.groups()
    try:
        values = ", ".join(str(value) for value in ast.literal_eval(arguments).values())
    except (ValueError, SyntaxError):
        return line
    return f"{values or name.replace('_', ' ')} → {result}"


def show_stages(box, lines: list[str], finished: bool) -> None:
    for stage in stages(lines, finished):
        # Not "with": leaving a "with" block would mark the stage as complete while it still runs.
        step = box.status(stage.label, type="step", state=stage.state, expanded=not finished)
        step.text("\n".join(stage.lines))  # plain text, because it can contain words from strangers
