"""Plays and controls music through the media controls built into Windows."""

import base64
import ctypes
import os
import subprocess
import webbrowser
from typing import Literal
from urllib.parse import quote, quote_plus

from pydantic import BaseModel, Field

from researchai.tools.apps import OpenAppArgs, open_app
from researchai.tools.registry import Tool, ToolError, ToolResult

VOLUME_KEYS = {"volume_up": 0xAF, "volume_down": 0xAE}
VOLUME_PRESSES = 5  # each press changes the volume by 2 percent

# Finds the player, gives it one order, and prints the state it is really in afterwards.
CONTROL = """
$action = '%s'; $wait = %d
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-Result($operation, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $null = $task.Wait(3000); $task.Result }
$type = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime]
$manager = Wait-Result ($type::RequestAsync()) $type
$until = (Get-Date).AddSeconds($wait)
do {
    $all = @($manager.GetSessions())
    if ($action -eq 'Play') { $player = $all | Where-Object SourceAppUserModelId -like '*spotify*' | Select-Object -First 1 }
    else {
        $player = $all | Where-Object { $_.GetPlaybackInfo().PlaybackStatus -eq 'Playing' } | Select-Object -First 1
        if (-not $player) { $player = $manager.GetCurrentSession() } }
    if (-not $player) { Start-Sleep -Milliseconds 500 }
} while (-not $player -and (Get-Date) -lt $until)
if (-not $player) { 'NoPlayer'; exit }
$accepted = Wait-Result ($player."Try${action}Async"()) ([bool])
$goal = @{ Play = 'Playing'; Pause = 'Paused' }[$action]
for ($i = 0; $goal -and $i -lt 15 -and $player.GetPlaybackInfo().PlaybackStatus -ne $goal; $i++) { Start-Sleep -Milliseconds 200 }
if ($goal) { [string]$player.GetPlaybackInfo().PlaybackStatus } elseif ($accepted) { 'Done' } else { 'Refused' }
"""


class PlayMusicArgs(BaseModel):
    query: str = Field(default="", max_length=150, description="Song or artist. Empty to just play music")
    app: Literal["spotify", "youtube"] = "spotify"


class MediaControlArgs(BaseModel):
    action: Literal["pause", "next", "previous", "volume_up", "volume_down"]


def control_player(action: Literal["Play", "Pause", "SkipNext", "SkipPrevious"], wait_seconds: int = 0) -> str:
    script = base64.b64encode((CONTROL % (action, wait_seconds)).encode("utf-16-le")).decode()
    try:
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-EncodedCommand", script],
            capture_output=True,
            text=True,
            timeout=wait_seconds + 8,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as error:
        raise ToolError("Windows did not let me control the music.") from error


def play_music(args: PlayMusicArgs) -> ToolResult:
    query = args.query.strip()
    if args.app == "youtube":
        webbrowser.open(f"https://www.youtube.com/results?search_query={quote_plus(query or 'music')}")
        return ToolResult(f"I opened YouTube results for {query or 'music'}. Please click the one you want.")
    if query:
        os.startfile(f"spotify:search:{quote(query, safe='')}")
        return ToolResult(f"I opened {query} in Spotify. Please press play on the one you want.")
    state = control_player("Play")
    if state == "NoPlayer":
        open_app(OpenAppArgs(name="Spotify"))
        state = control_player("Play", wait_seconds=9)
    if state != "Playing":
        raise ToolError("Spotify is open, but the music did not start. Please press play once.")
    return ToolResult("Playing music on Spotify.")


def media_control(args: MediaControlArgs) -> ToolResult:
    if key := VOLUME_KEYS.get(args.action):
        for _ in range(VOLUME_PRESSES):
            ctypes.windll.user32.keybd_event(key, 0, 0, 0)
            ctypes.windll.user32.keybd_event(key, 0, 2, 0)  # 2 means the key is released
        return ToolResult("Volume " + args.action.removeprefix("volume_") + ".")
    order, goal, reply = {
        "pause": ("Pause", "Paused", "Paused."),
        "next": ("SkipNext", "Done", "Next song."),
        "previous": ("SkipPrevious", "Done", "Previous song."),
    }[args.action]
    state = control_player(order)
    if state == "NoPlayer":
        raise ToolError("Nothing is playing.")
    if state != goal:
        raise ToolError("The music app did not accept that.")
    return ToolResult(reply)


play_music_tool = Tool(
    name="play_music",
    description="Plays music on Spotify, or searches for a song on Spotify or YouTube.",
    args_model=PlayMusicArgs,
    run=play_music,
)
media_control_tool = Tool(
    name="media_control",
    description="Pauses music, changes the song or changes the volume.",
    args_model=MediaControlArgs,
    run=media_control,
    offered=False,
)
