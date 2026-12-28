"""Decides whether a valid tool request may run."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol

# Their results may contain private text
PRIVATE_TOOLS = {"read_document", "search_documents", "search_memory"}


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
    """Allows known tools, but protects private text. Use one instance per conversation.

    A malicious document could tell the model to put private text into a web search.
    So once a document or an old conversation has been read, every web search needs the user's
    approval. Pass the history when continuing a saved conversation, so this is not forgotten.
    """

    def __init__(self, history: Sequence[dict[str, Any]] = ()) -> None:
        self._private_text_was_read = any(m.get("tool_name") in PRIVATE_TOOLS for m in history)

    def check(self, context: ToolExecutionContext) -> Decision:
        if context.tool_name == "calculator":
            return Decision.ALLOW
        if context.tool_name in PRIVATE_TOOLS:
            self._private_text_was_read = True
            return Decision.ALLOW
        if context.tool_name == "web_search":
            return Decision.ASK_HUMAN if self._private_text_was_read else Decision.ALLOW
        return Decision.DENY
