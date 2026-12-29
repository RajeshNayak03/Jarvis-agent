"""Actions on the computer: close apps, type, open files, take screenshots and lock the screen."""

import ctypes
import os
import re
import subprocess
import time
import winreg
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from researchai.tools.apps import find_app, installed_apps
from researchai.tools.registry import Tool, ToolError, ToolResult

user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")
user32.GetForegroundWindow.restype = wintypes.HWND
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
for function in ("IsWindowVisible", "SetForegroundWindow", "GetWindowTextLengthW"):
    getattr(user32, function).argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
]  # fmt: skip

WM_CLOSE = 0x0010
WINDOW_WAIT_SECONDS = 8
SEARCH_SECONDS = 8
# Text typed here could run as a command, so typing is refused.
TERMINALS = {"windowsterminal", "powershell", "pwsh", "cmd", "conhost", "openconsole", "code", "wt", "bash", "mintty"}
# Opening a program or script by a misheard name would run it, so only these files are opened.
FILE_TYPES = set(
    ".pdf .txt .md .doc .docx .xls .xlsx .csv .ppt .pptx .rtf .odt"
    " .jpg .jpeg .png .gif .webp .bmp .mp3 .wav .m4a .mp4 .mkv .mov .avi".split()
)
FOLDER_KEYS = {
    "desktop": "Desktop",
    "documents": "Personal",
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "pictures": "My Pictures",
    "music": "My Music",
    "videos": "My Video",
}
SCREENSHOT = """
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$area = [System.Windows.Forms.SystemInformation]::VirtualScreen
$image = New-Object System.Drawing.Bitmap $area.Width, $area.Height
[System.Drawing.Graphics]::FromImage($image).CopyFromScreen($area.Location, [System.Drawing.Point]::Empty, $area.Size)
$image.Save($env:SCREENSHOT_FILE)
"""


class NoArgs(BaseModel):
    pass


class CloseAppArgs(BaseModel):
    name: str = Field(min_length=1, max_length=80, description="App name, e.g. Notepad")


class TypeTextArgs(BaseModel):
    text: str = Field(min_length=1, max_length=1000, description="The text to type")
    app: str = Field(default="", max_length=80, description="App to type in. Empty for the current window")


class OpenFileArgs(BaseModel):
    name: str = Field(min_length=1, max_length=150, description="File or folder name, such as Downloads")
    kind: Literal["any", "folder"] = "any"


def windows() -> list[tuple[int, str, str]]:
    """Every visible window: handle, title and program name."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def add(handle, _):
        if user32.IsWindowVisible(handle) and user32.GetWindowTextLengthW(handle):
            found.append((handle, *describe(handle)))
        return True

    user32.EnumWindows(add, 0)
    return found


def describe(handle: int) -> tuple[str, str]:
    title = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(handle, title, 300)
    number = wintypes.DWORD()
    user32.GetWindowThreadProcessId(handle, ctypes.byref(number))
    path, size = ctypes.create_unicode_buffer(500), wintypes.DWORD(500)
    process = kernel32.OpenProcess(0x1000, False, number.value)  # may only read basic information
    if process:
        kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size))
        kernel32.CloseHandle(process)
    return title.value, Path(path.value).stem.casefold()


def belongs_to(app: str, title: str, program: str) -> bool:
    """True if a window is from this app. A web page that only mentions the app does not count."""
    app = app.casefold()
    ending = re.split(r" [-–—] ", title.replace("\u200b", "").casefold())[-1].strip()
    # explorer also owns the desktop and the taskbar
    return ending == app or (program == app.split()[-1] and program != "explorer")


def windows_of(name: str) -> tuple[str, list[int]]:
    app = find_app(re.sub(r"^(the|my) | (app|window)$", "", name.casefold().strip(" .")), installed_apps()) or name
    return app, [handle for handle, title, program in windows() if belongs_to(app, title, program)]


def close_app(args: CloseAppArgs) -> ToolResult:
    app, found = windows_of(args.name)
    if not found:
        raise ToolError(f"{app} is not open.")
    for handle in found:
        user32.PostMessageW(handle, WM_CLOSE, 0, 0)  # like clicking X, so the app can still ask to save
    for _ in range(15):
        time.sleep(0.2)
        if not windows_of(args.name)[1]:
            return ToolResult(f"Closed {app}.")
    raise ToolError(f"I asked {app} to close, but it is still open. It may be asking you to save.")


class KeyboardInput(ctypes.Structure):
    _fields_ = [
        ("key", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t),
    ]  # fmt: skip


class Input(ctypes.Structure):
    # Windows expects the size of its largest kind of input, so 8 bytes are added.
    _fields_ = [("type", wintypes.DWORD), ("keyboard", KeyboardInput), ("padding", ctypes.c_ubyte * 8)]


def press(characters: str) -> None:
    data = characters.encode("utf-16-le")
    codes = [int.from_bytes(data[i : i + 2], "little") for i in range(0, len(data), 2)]
    keys = [Input(1, KeyboardInput(0, code, flags, 0, 0)) for code in codes for flags in (4, 6)]
    if user32.SendInput(len(keys), (Input * len(keys))(*keys), ctypes.sizeof(Input)) != len(keys):
        raise ToolError("Windows did not let me type there.")


def type_text(args: TypeTextArgs) -> ToolResult:
    if args.app:
        until = time.monotonic() + WINDOW_WAIT_SECONDS
        while user32.GetForegroundWindow() not in (found := windows_of(args.app)[1]):
            if time.monotonic() > until:
                raise ToolError(f"{args.app} is not in front, so I did not type.")
            if found:
                user32.SetForegroundWindow(found[0])
            time.sleep(0.3)
        time.sleep(0.5)  # the window appears a moment before it accepts text
    target = user32.GetForegroundWindow()
    title, program = describe(target) if target else ("", "")
    if not program or program in TERMINALS:
        raise ToolError("Please click where you want the text first. I do not type in a terminal or code editor.")
    text = " ".join(args.text.split())  # never presses Enter, which could send a message
    for i in range(0, len(text), 20):
        if user32.GetForegroundWindow() != target:
            raise ToolError("Another window came to the front, so I stopped typing.")
        press(text[i : i + 20])
        time.sleep(0.03)
    time.sleep(0.5)  # closing the app at once would lose text it has not received yet
    return ToolResult(f"Typed in {title or program}.")


def folder_path(name: str) -> Path:
    key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"  # correct with OneDrive too
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as folders:
        return Path(os.path.expandvars(winreg.QueryValueEx(folders, FOLDER_KEYS[name])[0]))


def user_files() -> list[Path]:
    """Folders, documents, pictures and media files in the user's own folders."""
    until = time.monotonic() + SEARCH_SECONDS
    found = []
    for folder in search_folders():
        for path, inner, files in os.walk(folder):
            inner[:] = [x for x in inner if not x.startswith((".", "$")) and x not in ("node_modules", "site-packages")]
            found += [Path(path, folder_name) for folder_name in inner]
            found += [Path(path, file) for file in files if Path(file).suffix.casefold() in FILE_TYPES]
            if time.monotonic() > until:
                break
    return found


def find_file(name: str, kind: str = "any") -> Path | None:
    """The best file or folder whose name contains every word."""
    # A plural also finds the singular: "units" finds "unit".
    words = [word.removesuffix("s") if len(word) > 3 else word for word in re.findall(r"\w+", name.casefold())]
    found = [path for path in user_files() if words and all(word in path.name.casefold() for word in words)]
    if kind == "folder":
        found = [path for path in found if path.is_dir()]
    # The least extra text in the name wins, and then the newest.
    return min(found, key=lambda path: (len(path.stem) - len(name) > 4, -path.stat().st_mtime), default=None)


def knows_file(name: str) -> bool:
    return name in FOLDER_KEYS or find_file(name) is not None


def search_folders() -> list[Path]:
    return [folder_path(name) for name in ("desktop", "documents", "downloads", "pictures")]


def open_file(args: OpenFileArgs) -> ToolResult:
    name = args.name.casefold().strip(" .")
    if name in FOLDER_KEYS:
        os.startfile(folder_path(name))
        return ToolResult(f"Opening your {name} folder.")
    file = find_file(name, args.kind) or find_file(name)
    if file is None:
        raise ToolError(f"I found no file or folder called {args.name} in Desktop, Documents, Downloads or Pictures.")
    os.startfile(file)
    return ToolResult(f"Opening {file.name}.")


def lock_computer(args: NoArgs) -> ToolResult:
    if not user32.LockWorkStation():
        raise ToolError("Windows did not lock the screen.")
    return ToolResult("Locked.")


def computer_tools(screenshots_folder: Path) -> list[Tool]:
    def take_screenshot(args: NoArgs) -> ToolResult:
        screenshots_folder.mkdir(parents=True, exist_ok=True)
        file = screenshots_folder / f"{datetime.now():%Y-%m-%d-%H%M%S}.png"
        try:
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", SCREENSHOT],
                env={**os.environ, "SCREENSHOT_FILE": str(file)},
                capture_output=True,
                timeout=15,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise ToolError("The screenshot failed.") from error
        if not file.exists():
            raise ToolError("The screenshot failed.")
        return ToolResult(f"Screenshot saved as {file.name}.")

    return [
        Tool("open_file", "Opens a file or folder of the user by its name.", OpenFileArgs, open_file),
        Tool("close_app", "Closes an app.", CloseAppArgs, close_app, offered=False),
        Tool("type_text", "Types text into a window.", TypeTextArgs, type_text, offered=False),
        Tool("take_screenshot", "Saves a picture of the screen.", NoArgs, take_screenshot, offered=False),
        Tool("lock_computer", "Locks the screen.", NoArgs, lock_computer, offered=False),
    ]
