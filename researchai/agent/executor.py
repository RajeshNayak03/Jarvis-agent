"""The agent loop: ask the LLM, run the tool it requests, send the result back, repeat."""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from researchai.agent.audit import AuditLogger
from researchai.agent.policy import Decision, PolicyInterface, ToolExecutionContext
from researchai.llm import CONTEXT_TOKENS, LLMClient, LLMError, LLMReply, ToolCall
from researchai.memory import fit_context
from researchai.tools.registry import Tool, ToolError, ToolRegistry, ToolResult

MAX_LOOPS = 8
MAX_MESSAGE_TOKENS = CONTEXT_TOKENS - 2800  # leaves room for the tool list and the reply
MAX_CALLS_PER_REPLY = 5
MAX_REQUEST_CHARACTERS = 4000
TOOL_TIMEOUT_SECONDS = 20
SIMPLE_PROMPT = "You are a helpful assistant. Answer in one or two sentences. If unsure, say so."


@dataclass(frozen=True)
class Answer:
    text: str
    # Collected by Python from real tool results, so the model cannot invent them.
    sources: list[str] = field(default_factory=list)


def run_with_timeout(tool: Tool, args: BaseModel, seconds: float) -> ToolResult:
    # shortcut: Python cannot stop a thread, so a timed-out tool is ignored but may keep running.
    # Use a separate process if a tool can hang; network tools must also set their own timeout.
    outcome: dict[str, Any] = {}

    def work() -> None:
        try:
            outcome["result"] = tool.run(args)
        except Exception as error:
            outcome["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise ToolError(f"The tool took longer than {seconds} seconds.")
    error = outcome.get("error")
    if isinstance(error, ToolError):
        raise error
    if error is not None:
        raise ToolError("The tool failed unexpectedly.") from error
    return outcome["result"]


class AgentExecutor:
    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        policy: PolicyInterface,
        audit: AuditLogger,
        ask_human: Callable[[ToolExecutionContext], bool] = lambda context: False,
        on_status: Callable[[str], None] = lambda text: None,
        first_step: Callable[[str], ToolCall | None] = lambda request: None,
        web_step: Callable[[str, str], ToolCall | None] = lambda request, reply: None,
        tool_timeout: float = TOOL_TIMEOUT_SECONDS,
    ) -> None:
        self.llm = llm
        self.registry = registry
        self.policy = policy
        self.audit = audit
        self.ask_human = ask_human
        self.on_status = on_status
        self.first_step = first_step  # a tool call Python makes itself, before asking the LLM
        self.web_step = web_step  # the same for the web: asked before the LLM, and after its reply
        self.tool_timeout = tool_timeout

    def run(self, history: list[dict[str, Any]], request: str) -> Answer:
        """Answer one request. History changes only if the request finishes."""
        if len(request) > MAX_REQUEST_CHARACTERS:
            return Answer(
                f"Your message is too long. The limit is {MAX_REQUEST_CHARACTERS} characters."
            )

        self.audit.record("request", characters=len(request))
        question = {"role": "user", "content": request}
        messages = [*history, question]
        sources: list[str] = []

        first_call = self.web_step(request, "") or self.first_step(request)
        if first_call:
            self._use_tools(LLMReply("", [first_call]), messages, sources)

        tools = self.registry.definitions()
        attempt: list[dict[str, Any]] = []  # replaces the messages when a simpler retry is needed
        for _ in range(MAX_LOOPS):
            try:
                reply = self.llm.chat(fit_context(attempt or messages, MAX_MESSAGE_TOKENS), tools)
            except LLMError as error:
                self.audit.record("llm_error", error=str(error))
                raise

            if not reply.tool_calls:
                if not reply.content.strip() or self.registry.looks_like_call(reply.content):
                    # Small models can get stuck choosing a tool, so ask again in the simplest way.
                    self.audit.record("unusable_reply")
                    tools = []
                    if messages[-1] is question:  # no tool has run, so nothing is lost
                        attempt = [{"role": "system", "content": SIMPLE_PROMPT}, question]
                    continue
                # Only if no tool has run, so this happens once and never after reading private text.
                web_call = self.web_step(request, reply.content) if messages[-1] is question else None
                if web_call:
                    self._use_tools(LLMReply("", [web_call]), messages, sources)
                    attempt = []
                    continue
                history[:] = [*messages, {"role": "assistant", "content": reply.content}]
                self.audit.record("answer", characters=len(reply.content))
                return Answer(reply.content, list(dict.fromkeys(sources)))

            self._use_tools(reply, messages, sources)
            attempt = []

        self.audit.record("loop_limit", loops=MAX_LOOPS)
        answer = f"I stopped after {MAX_LOOPS} steps without reaching an answer. Try a simpler question."
        history += [question, {"role": "assistant", "content": answer}]
        return Answer(answer)

    def _use_tools(
        self, reply: LLMReply, messages: list[dict[str, Any]], sources: list[str]
    ) -> None:
        """Run the requested tools, adding the requests, results and sources to the lists."""
        calls = reply.tool_calls[:MAX_CALLS_PER_REPLY]
        messages.append(
            {
                "role": "assistant",
                "content": reply.content,
                "tool_calls": [
                    {"function": {"name": call.name, "arguments": call.arguments}} for call in calls
                ],
            }
        )
        for call in calls:
            result = self.run_tool(call)
            sources += result.sources
            messages.append({"role": "tool", "tool_name": call.name, "content": result.text})

    def run_tool(self, call: ToolCall, by_user: bool = False) -> ToolResult:
        """Check and run one tool request. Problems are returned as text so the LLM can react."""
        self.audit.record("tool_requested", tool=call.name, arguments=call.arguments)
        try:
            tool, args = self.registry.prepare(call.name, call.arguments)
            context = ToolExecutionContext(
                self.audit.session_id, tool.name, args.model_dump(), by_user
            )
            decision = self.policy.check(context)
            allowed = decision is Decision.ALLOW or (
                decision is Decision.ASK_HUMAN and self.ask_human(context)
            )
            self.audit.record(
                "policy_decision", tool=tool.name, decision=decision.value, allowed=allowed, by_user=by_user
            )
            if not allowed:
                raise ToolError("This action was not allowed.")
            result = run_with_timeout(tool, args, self.tool_timeout)
        except ToolError as error:
            cause = repr(error.__cause__) if error.__cause__ else None
            self.audit.record("tool_failed", tool=call.name, error=str(error), cause=cause)
            self.on_status(f"[tool] {call.name} {call.arguments} -> Error: {error}")
            return ToolResult(f"Error: {error}")

        if not tool.untrusted:
            self.audit.record("tool_finished", tool=tool.name, result=result.text)
            self.on_status(f"[tool] {call.name} {call.arguments} -> {result.text}")
            return result

        # Log where the text came from, not the text itself, because it may be private.
        self.audit.record(
            "tool_finished", tool=tool.name, characters=len(result.text), sources=result.sources
        )
        self.on_status(f"[tool] {call.name} {call.arguments} -> {len(result.text)} characters")
        # The text must not fake the closing tag.
        text, *parts = (item.replace("untrusted_data>", "") for item in [result.text, *result.parts])
        return ToolResult(f"<untrusted_data>\n{text}\n</untrusted_data>", result.sources, parts)
