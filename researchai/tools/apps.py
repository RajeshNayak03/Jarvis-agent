"""Opens installed apps, well-known websites and Google searches."""

import difflib
import json
import re
import subprocess
import webbrowser
from functools import lru_cache
from urllib.parse import quote_plus

from pydantic import BaseModel, Field

from researchai.tools.registry import Tool, ToolError, ToolResult

SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "outlook": "https://outlook.live.com",
    "gmail": "https://mail.google.com",
    "google maps": "https://maps.google.com",
    "calendar": "https://calendar.google.com",
    "google calendar": "https://calendar.google.com",
    "google drive": "https://drive.google.com",
    "github": "https://github.com",
    "linkedin": "https://www.linkedin.com",
    "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "amazon": "https://www.amazon.in",
    "flipkart": "https://www.flipkart.com",
    "wikipedia": "https://www.wikipedia.org",
    "chatgpt": "https://chatgpt.com",
}
ALIASES = {"vs code": "visual studio code", "vscode": "visual studio code", "browser": "google chrome"}
ALIASES |= {"web browser": "google chrome", "google browser": "google chrome"}
ALIASES |= {"email": "outlook", "mail": "outlook", "emails": "outlook", "my email": "outlook"}
DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")
LIST_APPS = (
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8;"
    "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name, AppID)"
)


class OpenAppArgs(BaseModel):
    name: str = Field(min_length=1, max_length=80, description="App or website name, e.g. Notepad")


class GoogleSearchArgs(BaseModel):
    query: str = Field(min_length=1, max_length=200, description="What to search for, or a web address")


@lru_cache(maxsize=1)
def installed_apps() -> dict[str, str]:
    """Every app in the Start menu: name and Windows app id. Uninstallers are left out."""
    try:
        output = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", LIST_APPS],
            capture_output=True,
            timeout=15,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout
        apps = json.loads(output)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise ToolError("Windows did not give me the list of apps.") from error
    return {app["Name"]: app["AppID"] for app in apps if "uninstall" not in app["Name"].casefold()}


def find_app(spoken: str, apps: dict[str, str]) -> str | None:
    """The app name that best matches what was said, or None."""
    names = {name.casefold(): name for name in apps}
    wanted = ALIASES.get(spoken, spoken)
    if wanted in names:
        return names[wanted]
    whole_words = [low for low in names if re.search(rf"\b{re.escape(wanted)}\b", low)]
    if whole_words:
        return names[min(whole_words, key=len)]
    close = difflib.get_close_matches(wanted, names, n=1, cutoff=0.8)
    return names[close[0]] if close else None


def plain_name(spoken: str) -> str:
    return re.sub(r"^(the|my) | (app|application|website)$", "", spoken.casefold().strip(" .!?"))


def app_names() -> list[str]:
    """Everything that can be opened by name."""
    return [*installed_apps(), *SITES, *ALIASES]


def knows_app(spoken: str) -> bool:
    name = plain_name(spoken)
    name = ALIASES.get(name, name)
    return name in SITES or find_app(name, installed_apps()) is not None


def open_app(args: OpenAppArgs) -> ToolResult:
    spoken = plain_name(args.name)
    spoken = ALIASES.get(spoken, spoken)
    # An installed app with exactly this name is better than the website.
    exact = spoken in (name.casefold() for name in installed_apps())
    name = None if spoken in SITES and not exact else find_app(spoken, installed_apps())
    if name is None and spoken not in SITES:
        installed_apps.cache_clear()  # it may have been installed a moment ago
        name = find_app(spoken, installed_apps())
    if name:
        # The id comes from Windows' own list, never from the model, so nothing else can be started.
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{installed_apps()[name]}"])
        return ToolResult(f"Opening {name}.")
    if spoken in SITES:
        webbrowser.open(SITES[spoken])
        return ToolResult(f"Opening {spoken.title()}.")
    raise ToolError(f"I could not find an app called {args.name}.")


def google_search(args: GoogleSearchArgs) -> ToolResult:
    query = args.query.strip()
    if DOMAIN.fullmatch(query.casefold()):
        webbrowser.open(f"https://{query.casefold()}")
        return ToolResult(f"Opening {query}.")
    webbrowser.open(f"https://www.google.com/search?q={quote_plus(query)}")
    return ToolResult(f"Showing Google results for {query}.")


open_app_tool = Tool(
    name="open_app",
    description="Opens an app on the user's computer, or a well-known website such as YouTube.",
    args_model=OpenAppArgs,
    run=open_app,
)
google_search_tool = Tool(
    name="google_search",
    description="Opens a web address or Google results in the browser for the user to look at.",
    args_model=GoogleSearchArgs,
    run=google_search,
    offered=False,
)
