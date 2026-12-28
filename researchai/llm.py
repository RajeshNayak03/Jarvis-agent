"""The only file that knows which LLM provider we use."""

from dataclasses import dataclass, field
from typing import Any

import httpx
import ollama

from researchai.config import Settings

TIMEOUT_SECONDS = 120
CONTEXT_TOKENS = 8192  # how much text the model can see at once


class LLMError(Exception):
    """The model could not answer. The message is safe to show to the user."""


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
        try:
            reply = self._client.chat(
                model=self.settings.model,
                messages=messages,
                tools=tools,
                options={"num_ctx": CONTEXT_TOKENS},
            )
        except ConnectionError as error:
            raise LLMError(
                f"Cannot reach Ollama at {self.settings.host}. Open the Ollama app and try again."
            ) from error
        except ollama.ResponseError as error:
            raise LLMError(
                f"Ollama returned an error: {error.error}. "
                "Run 'ollama list' to see which models are installed."
            ) from error
        except httpx.TimeoutException as error:
            raise LLMError(f"The model took longer than {TIMEOUT_SECONDS} seconds. Try again.") from error
        except httpx.HTTPError as error:
            raise LLMError(f"The connection to Ollama failed: {error}") from error
        calls = [
            ToolCall(call.function.name, dict(call.function.arguments))
            for call in reply.message.tool_calls or []
        ]
        return LLMReply(reply.message.content or "", calls)
