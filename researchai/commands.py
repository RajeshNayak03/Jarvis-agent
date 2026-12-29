"""Recognises common commands without the LLM, so they are instant and reliable.

Anything not recognised here goes to the agent.
"""

import re
from datetime import datetime

from researchai.llm import ToolCall
from researchai.reminders import parse_when
from researchai.tools.apps import DOMAIN

POLITE = re.compile(r"^(?:(?:please|can you|could you|will you|would you|hey|okay|ok|now|then|and)[, ]+)+", re.I)
# Speech models often write "Jarvis opened Notepad" for "Jarvis, open Notepad".
HEARD_AS_PAST = re.compile(r"^(open|close|turn|play|add|cancel|start|type)(?:n?ed|d|s)\b", re.I)
COMMAND_WORDS = r"open|launch|start|remind|set|add|read|note|take|make|cancel|google|search|what|tell|calculate|how|play|pause|resume|close|type|lock"
SPLIT = re.compile(rf"(?<=[.?!])\s+|,? and (?:then )?(?=(?:{COMMAND_WORDS})\b)", re.I)

SIMPLE = [
    (r"(?:take|capture) (?:a )?screen ?shot(?: of (?:my|the) screen)?", "take_screenshot", ()),
    (r"lock (?:my |the )?(?:computer|pc|laptop|screen|system)", "lock_computer", ()),
    (r"close (?:the |my )?(.+?)(?: app| window)?", "close_app", ("name",)),
    (r"type(?! of\b)[,:]? (.+)", "type_text", ("text",)),
    (r"open (?:up )?(?:my |the )?(downloads|documents|desktop|pictures)(?: folder)?", "open_file", ("name",)),
    (r"open (?:up )?(?:my |the )?(music|videos) folder", "open_file", ("name",)),
    (r"open (?:my |the |a )?(?:file|document) (?:called |named )?(.+)", "open_file", ("name",)),
    (r"open (?:my |the )?(.+) (?:file|document)", "open_file", ("name",)),
    (r"open (?:my |the |a )?(.+) (folder)", "open_file", ("name", "kind")),
    (r"open (?:my |the |a )?(folder) (?:called |named )?(.+)", "open_file", ("kind", "name")),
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


OPEN_AND_PLAY = re.compile(
    r"\b(?:open|launch|start),? (?:up )?(?:the )?(spotify|youtube)(?: app)?,? (?:and |then )*(play\b.*?)(?=[.?!,]|\s+and\b|$)",
    re.I,
)
MUSIC = r"(?:music|songs?|tracks?|something|spotify)"
MEDIA = [
    (rf"(?:pause|stop)(?: (?:the|my|this))?(?: (?:{MUSIC}|video|playing))*", "pause"),
    (rf"(?:play |skip to )?(?:the )?next(?: {MUSIC}| one)?|skip(?: (?:the|this))?(?: {MUSIC}| one)?", "next"),
    (rf"(?:play |go back to )?(?:the )?(?:previous|last) {MUSIC}", "previous"),
    (r"(?:turn )?(?:the )?volume up|turn up the (?:volume|music)|turn (?:it|the music) up|(?:increase|raise) the volume|louder", "volume_up"),
    (r"(?:turn )?(?:the )?volume down|turn down the (?:volume|music)|turn (?:it|the music) down|(?:decrease|lower|reduce) the volume|quieter", "volume_down"),
]


def parse_media(text: str) -> ToolCall | None:
    for pattern, action in MEDIA:
        if re.fullmatch(pattern, text, re.I):
            return ToolCall("media_control", {"action": action})
    match = re.fullmatch(r"(?:play|resume|put on)\b(.*?)(?: (?:on|in|from) (spotify|youtube))?", text, re.I)
    if not match or re.search(r"\bgames?\b", text, re.I):
        return None
    query = re.sub(r"^(?:me )?(?:the song )?", "", match[1].strip(), flags=re.I)
    if re.fullmatch(rf"(?:(?:some|the|my|a|any) ?)?{MUSIC}?", query, re.I):
        query = ""
    return ToolCall("play_music", {"query": query, "app": (match[2] or "spotify").lower()})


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
    text = HEARD_AS_PAST.sub(r"\1", text)
    for pattern, tool, names in SIMPLE:
        if match := re.fullmatch(pattern, text, re.I):
            values = [value or "all" for value in match.groups()]
            values = ["folder" if name == "kind" else value for name, value in zip(names, values, strict=True)]
            return ToolCall(tool, dict(zip(names, values, strict=True)))
    if call := parse_media(text) or parse_math(text):
        return call
    if match := re.fullmatch(r"(?:set|start) (?:a |the |an )?(?:timer (?:for )?(.+)|(.+) timer)", text, re.I):
        when = f"in {match[1] or match[2]}"
        if parse_when(when, now or datetime.now()):
            return ToolCall("add_reminder", {"text": "your timer is finished", "when": when})
        return None
    if match := re.match(r"remind me (.+)", text, re.I):
        return _reminder(match[1], now or datetime.now())
    if match := re.fullmatch(r"(?:open|launch|start),? (?:up )?((?:\S+ ?){1,5})", text, re.I):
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
    text = OPEN_AND_PLAY.sub(r"\2 on \1", text)  # "open Spotify and play X" is one action
    whole = parse_command(text, now)
    if whole and not any(parse_command(part, now) for part in SPLIT.split(text)[1:]):
        return [whole]
    steps: list[ToolCall | str] = []
    for part in SPLIT.split(text):
        step = parse_command(part, now) or part
        last = steps[-1] if steps else None
        if isinstance(last, ToolCall) and last.name == "type_text" and isinstance(step, str):
            last.arguments["text"] += f". {step}"  # dictation can have several sentences
            continue
        if isinstance(step, ToolCall) and step.name == "type_text" and isinstance(last, ToolCall):
            if last.name == "open_app":  # "open Notepad and type hello" must wait for Notepad
                step.arguments["app"] = last.arguments["name"]
        if isinstance(step, str) and isinstance(last, str):
            steps[-1] += f" {step}"
        else:
            steps.append(step)
    return steps if any(isinstance(step, ToolCall) for step in steps) else [text]
