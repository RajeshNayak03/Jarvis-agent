"""Music commands. Nothing is really played or opened."""

import pytest

from researchai.commands import split_request
from researchai.tools import media
from researchai.tools.registry import ToolError


def play(query="", app="spotify"):
    return ("play_music", {"query": query, "app": app})


def control(action):
    return ("media_control", {"action": action})


@pytest.mark.parametrize(
    ("text", "steps"),
    [
        ("Open Spotify and play music.", [play()]),
        ("Open the Spotify app and play the music", [play()]),
        ("Open Spotify, play some songs", [play()]),
        ("Open YouTube and play Believer", [play("Believer", "youtube")]),
        ("Play music", [play()]),
        ("Play Believer by Imagine Dragons on Spotify", [play("Believer by Imagine Dragons")]),
        ("Open Notepad and play music", [("open_app", {"name": "Notepad"}), play()]),
        ("Open Spotify and play music and open Notepad", [play(), ("open_app", {"name": "Notepad"})]),
        ("Open Spotify", [("open_app", {"name": "Spotify"})]),
        ("Pause the music", [control("pause")]),
        ("Stop", [control("pause")]),
        ("Next song", [control("next")]),
        ("Play the next song", [control("next")]),
        ("Play the previous song", [control("previous")]),
        ("Turn the volume up", [control("volume_up")]),
        ("Turned the volume down", [control("volume_down")]),
        ("Volume down", [control("volume_down")]),
        ("Let's play a game", ["Let's play a game"]),
        ("Play a game with me", ["Play a game with me"]),
        ("Who wrote the play Hamlet?", ["Who wrote the play Hamlet?"]),
    ],
)
def test_music_commands(text, steps):
    assert [s if isinstance(s, str) else (s.name, s.arguments) for s in split_request(text)] == steps


@pytest.fixture
def world(monkeypatch):
    """Records what would happen. `states` are the replies of the music player."""
    opened, states = [], []
    monkeypatch.setattr(media, "control_player", lambda order, wait_seconds=0: states.pop(0))
    monkeypatch.setattr(media, "open_app", lambda args: opened.append(args.name))
    monkeypatch.setattr(media.os, "startfile", opened.append, raising=False)
    monkeypatch.setattr(media.webbrowser, "open", opened.append)
    return opened, states


def test_play_opens_spotify_only_when_needed(world):
    opened, states = world
    states[:] = ["Playing"]
    assert media.play_music(media.PlayMusicArgs()).text == "Playing music on Spotify."
    assert opened == []
    states[:] = ["NoPlayer", "Playing"]
    media.play_music(media.PlayMusicArgs())
    assert opened == ["Spotify"]


@pytest.mark.parametrize("state", ["Paused", "NoPlayer", ""])
def test_never_claims_music_that_did_not_start(world, state):
    world[1][:] = [state, state]
    with pytest.raises(ToolError, match="did not start"):
        media.play_music(media.PlayMusicArgs())


def test_a_song_opens_search_results_safely(world):
    media.play_music(media.PlayMusicArgs(query="a&b:c/d"))
    media.play_music(media.PlayMusicArgs(query="a&b", app="youtube"))
    assert world[0] == ["spotify:search:a%26b%3Ac%2Fd", "https://www.youtube.com/results?search_query=a%26b"]


def test_pause_when_nothing_plays(world):
    world[1][:] = ["NoPlayer"]
    with pytest.raises(ToolError, match="Nothing is playing"):
        media.media_control(media.MediaControlArgs(action="pause"))
