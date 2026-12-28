"""Reminders and timers: understands times, stores them, and announces them when due."""

import re
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from researchai.database import connect

NUMBERS = dict(
    zip("one two three four five six seven eight nine ten eleven twelve".split(), range(1, 13), strict=True)
) | {"a": 1, "an": 1, "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45, "sixty": 60}
NUMBER = r"\d+|" + "|".join(sorted(NUMBERS, key=len, reverse=True))
DURATION = re.compile(rf"(?:in |after |for )?({NUMBER}) (second|minute|hour|day)s?")
CLOCK = re.compile(
    r"(?:(today|tomorrow) )?(?:at )?(\d{1,2})[:. ]?(\d{2})? ?(am|pm|o'?clock)?"
    r"(?: (?:in the )?(morning|afternoon|evening|night|tonight))?(?: (today|tomorrow))?"
)


def parse_when(text: str, now: datetime) -> datetime | None:
    """Understand "in 10 minutes", "at 5:30 pm" or "tomorrow at 9". None if it is not a time."""
    text = re.sub(r"\b([ap])\.? ?m\b\.?", r"\1m", text.casefold()).replace("-", " ").strip(" .,!?")
    text = text.replace("half an hour", "30 minutes")
    if match := DURATION.fullmatch(text):
        number = NUMBERS.get(match[1]) or int(match[1] if match[1].isdigit() else 0)
        try:
            return now + timedelta(**{f"{match[2]}s": number})
        except OverflowError:
            return None
    match = CLOCK.fullmatch(text)
    if not match:
        return None
    hour, minute = int(match[2]), int(match[3] or 0)
    if hour > 23 or minute > 59:
        return None
    tomorrow = "tomorrow" in (match[1], match[6])
    half = match[4] if match[4] in ("am", "pm") else None
    if match[5]:
        half = "am" if match[5] == "morning" else "pm"
    if half and not 1 <= hour <= 12:
        half = None  # "17:30 in the evening" is already clear
    options = [hour]
    if half:
        options = [hour % 12 + (12 if half == "pm" else 0)]
    elif 1 <= hour <= 12:
        early, late = hour % 12, hour % 12 + 12
        options = [early, late] if not tomorrow else [early if hour in range(7, 12) else late]
    day = now + timedelta(days=int(tomorrow))
    times = [day.replace(hour=h, minute=minute, second=0, microsecond=0) for h in options]
    # Without am or pm, choose the next time the clock shows this.
    return min((t if t > now else t + timedelta(days=1)) for t in times)


def say_time(due: datetime, now: datetime) -> str:
    clock = due.strftime("%I:%M %p").lstrip("0")
    if due.date() == now.date():
        return clock
    if due.date() == (now + timedelta(days=1)).date():
        return f"{clock} tomorrow"
    return f"{clock} on {due:%d %B}"


class ReminderStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with connect(path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS reminders"
                " (id INTEGER PRIMARY KEY, text TEXT NOT NULL, due TEXT NOT NULL)"
            )

    def add(self, text: str, due: datetime) -> None:
        with connect(self.path) as db:
            db.execute("INSERT INTO reminders (text, due) VALUES (?, ?)", (text, due.isoformat()))

    def pending(self) -> list[tuple[int, str, datetime]]:
        with connect(self.path) as db:
            rows = db.execute("SELECT id, text, due FROM reminders ORDER BY due").fetchall()
        return [(number, text, datetime.fromisoformat(due)) for number, text, due in rows]

    def remove(self, numbers: list[int]) -> None:
        with connect(self.path) as db:
            db.executemany("DELETE FROM reminders WHERE id = ?", [(number,) for number in numbers])


def announce_due(store: ReminderStore, announce: Callable[[str], None], now: datetime) -> None:
    for number, text, due in store.pending():
        if due <= now:
            late = now - due > timedelta(minutes=1)
            announce(f"Reminder: {text}" + (f". This was due at {say_time(due, now)}." if late else "."))
            store.remove([number])  # after announcing, so a crash cannot lose it


def watch(store: ReminderStore, announce: Callable[[str], None], stop: threading.Event) -> None:
    """Check once a second until stopped. Runs in its own thread."""
    while not stop.wait(1):
        try:
            announce_due(store, announce, datetime.now())
        except Exception as error:  # one failure must not silently end all later reminders
            print(f"Warning: a reminder failed: {error}")
            stop.wait(10)
