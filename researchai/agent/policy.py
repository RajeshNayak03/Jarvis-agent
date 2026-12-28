"""Decides whether a valid tool request may run."""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol


@dataclass(frozen=True)
class ToolExecutionContext:
    """The facts about one tool call."""

    session_id: str
    tool_name: str
    arguments: dict[str, Any]


class Decision(Enum):
    ALLOW = "allow"
    DENY = "deny"
    ASK_HUMAN = "ask_human"


class PolicyInterface(Protocol):
    def check(self, context: ToolExecutionContext) -> Decision: ...


class DefaultPolicy:
    """Allows known tools, but protects documents. Use one instance per conversation.

    A malicious document could tell the model to put private text into a web search.
    So once a document has been read, every web search needs the user's approval.
    """

    def __init__(self) -> None:
        self._document_was_read = False

    def check(self, context: ToolExecutionContext) -> Decision:
        if context.tool_name == "calculator":
            return Decision.ALLOW
        if context.tool_name == "read_document":
            self._document_was_read = True
            return Decision.ALLOW
        if context.tool_name == "web_search":
            return Decision.ASK_HUMAN if self._document_was_read else Decision.ALLOW
        return Decision.DENY
