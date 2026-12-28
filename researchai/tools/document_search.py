"""Lets the agent find relevant passages in the uploaded documents."""

from pydantic import BaseModel, Field

from researchai.llm import LLMError
from researchai.rag import DocumentIndex
from researchai.tools.registry import Tool, ToolError, ToolResult

MAX_QUESTION_CHARACTERS = 300


class SearchDocumentsArgs(BaseModel):
    # Extra arguments are ignored: small models invent a "filename", and it is harmless here.
    question: str = Field(
        min_length=2,
        max_length=MAX_QUESTION_CHARACTERS,
        description="The question, as a full sentence",
    )


def document_search_tool(index: DocumentIndex) -> Tool:
    def search(args: SearchDocumentsArgs) -> ToolResult:
        names = index.names()
        if not names:
            raise ToolError("No documents are uploaded.")
        try:
            passages = index.search(args.question)
        except LLMError as error:
            raise ToolError(str(error)) from error
        if not passages:
            raise ToolError(
                "The documents do not contain this. Tell the user so. "
                f"Documents searched: {', '.join(names)}."
            )
        text = "\n\n".join(f"[{passage.label}]\n{passage.text}" for passage in passages)
        return ToolResult(
            text, [passage.label for passage in passages], [passage.text for passage in passages]
        )

    return Tool(
        name="search_documents",
        description=(
            "Finds passages in the user's uploaded documents that answer a question. "
            "Use it for any question about their documents, policies, notes or files."
        ),
        args_model=SearchDocumentsArgs,
        run=search,
        offered=False,  # Python runs it before every question
        untrusted=True,
    )
