"""The allowlist of tools. A tool that is not registered here cannot run."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError


class ToolError(Exception):
    """A tool could not do its job. The message is sent back to the LLM."""


@dataclass(frozen=True)
class ToolResult:
    text: str
    sources: list[str] = field(default_factory=list)  # URLs or documents the text came from
    parts: list[str] = field(default_factory=list)  # the text of each source, in the same order


@dataclass(frozen=True)
class Tool:
    name: str
    description: str  # the LLM reads this to decide when to use the tool
    args_model: type[BaseModel]  # the arguments the tool accepts
    run: Callable[[Any], ToolResult]  # the Python function that does the work
    offered: bool = True  # False hides it from the LLM: Python or a spoken command uses it instead
    untrusted: bool = False  # True when the text was written by strangers (web pages, documents)


class ToolRegistry:
    def __init__(self, *tools: Tool) -> None:
        self._tools = {tool.name: tool for tool in tools}

    def definitions(self) -> list[dict[str, Any]]:
        """Describe every tool in the format the LLM expects."""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.args_model.model_json_schema(),
                },
            }
            for tool in self._tools.values()
            if tool.offered
        ]

    def looks_like_call(self, text: str) -> bool:
        """True if the model wrote a tool request as ordinary text instead of really making it."""
        names = "|".join(map(re.escape, self._tools))
        return bool(re.match(rf"\W*(?:{names})\s*[({{]", text)) or '"arguments"' in text

    def prepare(self, name: str, arguments: dict[str, Any]) -> tuple[Tool, BaseModel]:
        """Check the name and arguments the LLM asked for."""
        tool = self._tools.get(name)
        if tool is None:
            raise ToolError(f"Unknown tool '{name}'. Available tools: {', '.join(self._tools)}.")
        try:
            return tool, tool.args_model.model_validate(arguments)
        except ValidationError as error:
            problems = "; ".join(
                f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors()
            )
            raise ToolError(f"Invalid arguments for '{name}'. {problems}.") from error
