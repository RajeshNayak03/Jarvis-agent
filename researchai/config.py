"""Settings, read from the .env file."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

DATA_DIR = Path(__file__).parent.parent / "data"
AUDIT_FILE = DATA_DIR / "audit.jsonl"
UPLOADS_DIR = DATA_DIR / "uploads"
MEMORY_FILE = DATA_DIR / "memory.db"
INDEX_FILE = DATA_DIR / "documents.db"
REPORTS_DIR = DATA_DIR / "reports"
REMINDERS_FILE = DATA_DIR / "reminders.db"
NOTES_DIR = DATA_DIR / "notes"
CORRECTIONS_FILE = DATA_DIR / "corrections.json"
SCREENSHOTS_DIR = DATA_DIR / "screenshots"


class ConfigError(Exception):
    """A required setting is missing."""


@dataclass(frozen=True)
class Settings:
    host: str
    model: str
    tavily_api_key: str | None = field(default=None, repr=False)  # repr=False keeps it out of logs


def load_settings() -> Settings:
    load_dotenv(override=True)  # VS Code terminals can hold old values, so .env wins
    host = os.getenv("OLLAMA_HOST")
    model = os.getenv("LLM_MODEL")
    if not host or not model:
        raise ConfigError("Missing settings. Copy .env.example to .env and try again.")
    return Settings(host=host, model=model, tavily_api_key=os.getenv("TAVILY_API_KEY") or None)
