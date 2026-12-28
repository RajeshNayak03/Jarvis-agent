"""Everyday tools: clock, reminders and notes."""

import re
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from researchai.reminders import ReminderStore, parse_when, say_time
from researchai.tools.registry import Tool, ToolError, ToolResult


class NoArgs(BaseModel):
    pass


class AddReminderArgs(BaseModel):
    text: str = Field(min_length=1, max_length=200, description="What to remind the user about")
    when: str = Field(max_length=60, description="For example: in 10 minutes, at 5:30 pm, tomorrow at 9")


class CancelReminderArgs(BaseModel):
    text: str = Field(min_length=1, max_length=200, description="Words from the reminder, or: all")


class AddNoteArgs(BaseModel):
    text: str = Field(min_length=1, max_length=1000, description="What to write down")
    list_name: str = Field(default="notes", max_length=40, description="For example: shopping list")


class ReadNotesArgs(BaseModel):
    list_name: str = Field(default="notes", max_length=40, description="For example: shopping list")


def assistant_tools(reminders: ReminderStore, notes_folder: Path) -> list[Tool]:
    def clock(args: NoArgs) -> ToolResult:
        now = datetime.now()
        return ToolResult(f"It is {say_time(now, now)} on {now:%A, %d %B %Y}.")

    def add_reminder(args: AddReminderArgs) -> ToolResult:
        now = datetime.now()
        due = parse_when(args.when, now)
        if due is None:
            raise ToolError("I did not understand the time. Say, for example: at 5:30 pm.")
        reminders.add(args.text, due)
        return ToolResult(f"Okay, at {say_time(due, now)}: {args.text}.")

    def list_reminders(args: NoArgs) -> ToolResult:
        now = datetime.now()
        items = [f"{text}, at {say_time(due, now)}" for _, text, due in reminders.pending()]
        return ToolResult("; ".join(items) + "." if items else "You have no reminders.")

    def cancel_reminder(args: CancelReminderArgs) -> ToolResult:
        wanted = args.text.casefold()
        found = [item for item in reminders.pending() if wanted == "all" or wanted in item[1].casefold()]
        if not found:
            raise ToolError("I found no reminder like that.")
        reminders.remove([number for number, _, _ in found])
        return ToolResult("Cancelled: " + "; ".join(text for _, text, _ in found) + ".")

    def note_file(list_name: str) -> Path:
        # Only letters and digits survive, so a name can never point to another folder.
        name = "-".join(re.findall(r"[^\W_]+", list_name.casefold())) or "notes"
        return notes_folder / f"list-{name}.txt"  # the prefix avoids reserved names such as "con"

    def add_note(args: AddNoteArgs) -> ToolResult:
        notes_folder.mkdir(parents=True, exist_ok=True)
        with note_file(args.list_name).open("a", encoding="utf-8") as file:
            file.write(" ".join(args.text.split()) + "\n")
        return ToolResult(f"Added to your {args.list_name}: {args.text}.")

    def read_notes(args: ReadNotesArgs) -> ToolResult:
        file = note_file(args.list_name)
        lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
        if not lines:
            return ToolResult(f"Your {args.list_name} is empty.")
        return ToolResult(f"Your {args.list_name}: " + "; ".join(lines[-20:]) + ".")

    return [
        Tool("clock", "Tells the current time and date.", NoArgs, clock, offered=False),
        Tool("add_reminder", "Sets a reminder or timer.", AddReminderArgs, add_reminder),
        Tool(
            "list_reminders", "Lists the user's reminders.", NoArgs, list_reminders, offered=False
        ),
        Tool(
            "cancel_reminder", "Cancels a reminder.", CancelReminderArgs, cancel_reminder, offered=False
        ),
        Tool("add_note", "Writes something in the user's notes or a list.", AddNoteArgs, add_note),
        Tool(
            "read_notes", "Reads the user's notes or a list.", ReadNotesArgs, read_notes, offered=False
        ),
    ]
