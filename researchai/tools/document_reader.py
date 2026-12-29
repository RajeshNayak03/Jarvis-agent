"""Lets the agent read files in the uploads folder, and nowhere else."""

from collections.abc import Collection
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from researchai.documents import DocumentError, extract_text, list_documents
from researchai.tools.registry import Tool, ToolError, ToolResult

PART_CHARACTERS = 4000  # long documents are read in parts so they fit in the model's context


class ReadDocumentArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255, description="File name, for example report.pdf")
    part: int = Field(default=1, ge=1, description="Leave out to read from the start.")

    @field_validator("part", mode="before")
    @classmethod
    def _empty_means_start(cls, value: object) -> object:
        return 1 if value is None else value  # small models send null


def document_reader_tool(uploads: Path, only: Collection[str] = ()) -> Tool:
    """With names in "only", the other documents cannot be read."""

    def read(args: ReadDocumentArgs) -> ToolResult:
        # Choosing from the real file list means "../.env" or "C:/secret.txt" can never match.
        files = {
            name.lower(): path
            for name, path in list_documents(uploads).items()
            if not only or name in only
        }
        path = files.get(args.filename.lower())
        if path is None:
            available = ", ".join(sorted(file.name for file in files.values())) or "none"
            raise ToolError(f"No document with that name. Available documents: {available}.")

        try:
            text = extract_text(path)
        except DocumentError as error:
            raise ToolError(str(error)) from error
        parts = -(-len(text) // PART_CHARACTERS)  # division rounded up
        part = min(args.part, parts)  # small models guess too high; the label shows what they got
        start = (part - 1) * PART_CHARACTERS
        label = f"{path.name} (part {part} of {parts})"
        return ToolResult(f"{label}\n{text[start : start + PART_CHARACTERS]}", [label])

    return Tool(
        name="read_document",
        description=(
            "Reads one whole document from the start. Use it only to summarise or show a named file. "
            "If you do not know the file name, guess one and the available names are returned."
        ),
        args_model=ReadDocumentArgs,
        run=read,
        untrusted=True,
    )
