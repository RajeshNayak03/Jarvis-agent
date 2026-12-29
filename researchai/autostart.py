"""Starts the voice agent when you sign in to Windows.

python -m researchai.autostart on
python -m researchai.autostart off
"""

import os
import sys
from pathlib import Path

from researchai.config import DATA_DIR

STARTUP_FILE = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup/Jarvis.cmd"
PROJECT = DATA_DIR.parent
WAIT_SECONDS = 20  # lets Windows prepare the microphone and Ollama first


def script(python: str, project: Path) -> str:
    # In this kind of file a percent sign must be doubled. "pause" keeps an error readable.
    python, folder = python.replace("%", "%%"), str(project).replace("%", "%%")
    return f"""@echo off
chcp 65001 >nul
if not "%~1"=="run" start "Jarvis" /min cmd /c "%~f0" run & exit /b
title Jarvis - close this window to stop listening
cd /d "{folder}" || (pause & exit /b)
echo Jarvis starts in {WAIT_SECONDS} seconds. Close this window to cancel.
timeout /t {WAIT_SECONDS} /nobreak >nul
"{python}" -m researchai.voice || pause
"""


def main(arguments: list[str]) -> int:
    if arguments == ["on"]:
        STARTUP_FILE.write_text(script(sys.executable, PROJECT), encoding="utf-8")
        print("On. Jarvis will start each time you sign in, and the microphone will then be on.")
    elif arguments == ["off"]:
        STARTUP_FILE.unlink(missing_ok=True)
        print("Off. Jarvis will no longer start by itself. A running one keeps running until you close it.")
    else:
        print(f"Autostart is {'on' if STARTUP_FILE.exists() else 'off'}. Use: python -m researchai.autostart on|off")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
