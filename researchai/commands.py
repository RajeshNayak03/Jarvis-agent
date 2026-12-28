"""Recognises common commands without the LLM, so they are instant and reliable.

Anything not recognised here goes to the agent.
"""

import re
from datetime import datetime

from researchai.llm import ToolCall
from researchai.reminders import parse_when
from researchai.tools.apps import DOMAIN

POLITE = re.compile(r"^(?:(?:please|can you|could you|will you|would you|hey|okay|ok|now|then|and)[, ]+)+", re.I)
COMMAND_WORDS = r"open|launch|start|remind|set|add|read|note|take|make|cancel|google|search|what|tell|calculate|how"
SPLIT = re.compile(rf"(?<=[.?!])\s+|,? and (?:then )?(?=(?:{COMMAND_WORDS})\b)", re.I)

SIMPLE = [
    (r"(?:what(?:'s| is) the (?:time|date)|what time is it|what day is it|tell me the time)(?: now| today)?", "clock", ()),
    (r"(?:what(?:'s| are)|list|show|read|tell me) (?:me )?my (?:reminders|timers)", "list_reminders", ()),
    (r"cancel (?:all|all my|all the|my) (?:reminders|timers)()", "cancel_reminder", ("text",)),
    (r"cancel (?:the|my) (timer)", "cancel_reminder", ("text",)),
    (r"cancel (?:the|my) reminder (?:to |about |for )?(.+)", "cancel_reminder", ("text",)),
    (r"add (.+) to (?:my |the )?(.*\blist|notes)", "add_note", ("text", "list_name")),
    (r"(?:take|make) a note(?: that| to|:|,)? (.+)", "add_note", ("text",)),
    (r"note(?: that| down|:|,) (.+)", "add_note", ("text",)),
    (r"(?:read|show|what(?:'s| is) (?:on|in)|open) (?:me )?my (.*\blist|notes)", "read_notes", ("list_name",)),
    (r"(?:search google for|google search(?: for)?|google|search on google for) (.+)", "google_search", ("query",)),
]


MATH_WORDS = [
    (r"(\d+(?:\.\d+)?) ?(?:%|percent) of (\d+(?:\.\d+)?)", r"\1 / 100 * \2"),
    (r"\b(?:multiplied by|times|into|x)\b|×", "*"),
    (r"\b(?:divided by|over)\b|÷", "/"),
    (r"\bplus\b", "+"),
    (r"\bminus\b", "-"),
    (r"\bto the power of\b|\^", "**"),
]


def parse_math(text: str) -> ToolCall | None:
    """Recognise plain arithmetic, because small models often calculate wrongly in their head."""
    text = re.sub(r"^(?:what(?:'s| is)|calculate|how much is|work out) ", "", text.casefold())
    text = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", text)  # 72,340
    for words, symbol in MATH_WORDS:
        text = re.sub(words, symbol, text)
    if re.fullmatch(r"[\d.\s()+*/-]+", text) and re.search(r"\d\s*\)*\s*[-+*/]+\s*\(*\s*\d", text):
        return ToolCall("calculator", {"expression": " ".join(text.split())})
    return None


def parse_command(text: str, now: datetime | None = None) -> ToolCall | None:
    text = POLITE.sub("", text.strip()).strip(" .,!?")
    text = re.sub(r",? please$", "", text, flags=re.I)
    for pattern, tool, names in SIMPLE:
        if match := re.fullmatch(pattern, text, re.I):
            values = [value or "all" for value in match.groups()]
            return ToolCall(tool, dict(zip(names, values, strict=True)))
    if call := parse_math(text):
        return call
    if match := re.fullmatch(r"(?:set|start) (?:a |the |an )?(?:timer (?:for )?(.+)|(.+) timer)", text, re.I):
        when = f"in {match[1] or match[2]}"
        if parse_when(when, now or datetime.now()):
            return ToolCall("add_reminder", {"text": "your timer is finished", "when": when})
        return None
    if match := re.match(r"remind me (.+)", text, re.I):
        return _reminder(match[1], now or datetime.now())
    if match := re.fullmatch(r"(?:open|launch|start) (?:up )?((?:\S+ ?){1,5})", text, re.I):
        target = match[1].strip()
        if DOMAIN.fullmatch(target.casefold()):
            return ToolCall("google_search", {"query": target})
        return ToolCall("open_app", {"name": target})
    return None


def _reminder(text: str, now: datetime) -> ToolCall | None:
    words = text.split()

    def reminder(what: list[str], when: list[str]) -> ToolCall | None:
        what_text = re.sub(r"^(?:to|about|that) ", "", " ".join(what)).strip(" ,.")
        if what_text and parse_when(" ".join(when), now):
            return ToolCall("add_reminder", {"text": what_text, "when": " ".join(when)})
        return None

    # The longest ending that is a time wins, so "tomorrow at 9" is not cut to "at 9".
    for i in range(1, len(words)):
        if words[i].casefold() in ("in", "at", "after", "today", "tomorrow") and (
            found := reminder(words[:i], words[i:])
        ):
            return found
    for i in range(len(words) - 1, 0, -1):  # "remind me in 5 minutes to stretch"
        if words[i].casefold() in ("to", "about", "that") and (found := reminder(words[i:], words[:i])):
            return found
    return None


def split_request(text: str, now: datetime | None = None) -> list[ToolCall | str]:
    """Split "open Notepad and remind me ..." into steps: commands, and text for the agent."""
    whole = parse_command(text, now)
    if whole and not any(parse_command(part, now) for part in SPLIT.split(text)[1:]):
        return [whole]
    steps: list[ToolCall | str] = []
    for part in SPLIT.split(text):
        step = parse_command(part, now) or part
        if isinstance(step, str) and steps and isinstance(steps[-1], str):
            steps[-1] += f" {step}"
        else:
            steps.append(step)
    return steps if any(isinstance(step, ToolCall) for step in steps) else [text]
