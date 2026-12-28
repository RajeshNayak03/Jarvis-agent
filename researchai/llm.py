"""The only file that knows which LLM provider we use."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx
import ollama
from pydantic import BaseModel, ValidationError

from researchai.config import Settings

TIMEOUT_SECONDS = 120
EMBED_MODEL = "nomic-embed-text"  # turns text into numbers for document search
MAX_JSON_TOKENS = 800  # stops a small model that repeats itself forever
KEEP_LOADED = "30m"  # keeps the model in memory, so the next answer starts quickly
CONTEXT_TOKENS = 8192  # how much text the model can see at once


class LLMError(Exception):
    """The model could not answer. The message is safe to show to the user."""


class BadReplyError(LLMError):
    """The model answered, but not in the format we asked for."""


@dataclass(frozen=True)
class ToolCall:
    """The LLM's request to use a tool. It is only data: nothing has run yet."""

    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class LLMReply:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = ollama.Client(host=settings.host, timeout=TIMEOUT_SECONDS)

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply:
        """Send the whole conversation and the tool list, and return the model's reply."""
        with self._clear_errors():
            reply = self._client.chat(
                model=self.settings.model,
                messages=messages,
                tools=tools,
                options={"num_ctx": CONTEXT_TOKENS},
                keep_alive=KEEP_LOADED,
            )
        calls = [
            ToolCall(call.function.name, dict(call.function.arguments))
            for call in reply.message.tool_calls or []
        ]
        return LLMReply(reply.message.content or "", calls)

    def chat_json[Reply: BaseModel](
        self, messages: list[dict[str, Any]], reply_type: type[Reply], attempts: int = 2
    ) -> Reply:
        """Ask for an answer in a fixed structure, and check that we got it."""
        for _ in range(attempts):
            with self._clear_errors():
                reply = self._client.chat(
                    model=self.settings.model,
                    messages=messages,
                    format=reply_type.model_json_schema(),
                    options={"num_ctx": CONTEXT_TOKENS, "num_predict": MAX_JSON_TOKENS},
                )
            try:
                return reply_type.model_validate_json(reply.message.content or "")
            except ValidationError:
                continue
        raise BadReplyError("The model did not return the expected format.")

    def embed(self, texts: list[str], query: bool = False) -> list[list[float]]:
        """Turn each text into a list of numbers that represents its meaning."""
        prefix = "search_query: " if query else "search_document: "  # this model expects these
        with self._clear_errors():
            reply = self._client.embed(model=EMBED_MODEL, input=[prefix + text for text in texts])
        return [list(embedding) for embedding in reply.embeddings]

    @contextmanager
    def _clear_errors(self) -> Iterator[None]:
        """Turn technical problems into messages a user can act on."""
        try:
            yield
        except ConnectionError as error:
            raise LLMError(
                f"Cannot reach Ollama at {self.settings.host}. Open the Ollama app and try again."
            ) from error
        except ollama.ResponseError as error:
            raise LLMError(
                f"Ollama returned an error: {error.error}. "
                "If a model is missing, install it with 'ollama pull' and its name."
            ) from error
        except httpx.TimeoutException as error:
            raise LLMError(f"The model took longer than {TIMEOUT_SECONDS} seconds. Try again.") from error
        except httpx.HTTPError as error:
            raise LLMError(f"The connection to Ollama failed: {error}") from error
