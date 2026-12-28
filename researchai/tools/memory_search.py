"""Lets the agent look for something said in an earlier conversation."""

from pydantic import BaseModel, ConfigDict, Field

from researchai.memory import ConversationStore
from researchai.tools.registry import Tool, ToolError, ToolResult

MAX_MESSAGE_CHARACTERS = 200


class SearchMemoryArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=200, description="Key words, for example: name")


def memory_search_tool(store: ConversationStore) -> Tool:
    def search(args: SearchMemoryArgs) -> ToolResult:
        found = store.search(args.query)
        if not found:
            raise ToolError("Nothing about that in earlier conversations.")
        speakers = {"user": "User said", "assistant": "You answered"}
        text = "\n".join(
            f"{time[:10]} {speakers[role]}: {content[:MAX_MESSAGE_CHARACTERS]}"
            for role, content, time in found
        )
        return ToolResult(text, [f"earlier conversation, {time[:10]}" for _, _, time in found])

    return Tool(
        name="search_memory",
        description=(
            "Searches earlier conversations with the user. Use it when the user asks about "
            "themselves or something said before, and the answer is not in this conversation."
        ),
        args_model=SearchMemoryArgs,
        run=search,
        untrusted=True,
    )
