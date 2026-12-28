"""Voice tests with artificial sound. The microphone is never used."""

import numpy as np
import pytest

from researchai.agent.policy import ToolExecutionContext
from researchai.voice import BLOCK, Voice, after_wake_word, next_utterance, spoken_form


def sound(seconds, volume):
    noise = np.random.default_rng(1).normal(0, volume, int(seconds * 16000) // BLOCK * BLOCK)
    return list(noise.astype(np.float32).reshape(-1, BLOCK))


@pytest.mark.parametrize("background", [0.0, 0.003, 0.02])
def test_speech_is_cut_out_of_background(background):
    blocks = sound(2, background) + sound(1.5, 0.2) + sound(2, background)
    found = next_utterance(iter(blocks))
    assert 1.5 <= len(found) / 16000 <= 3


def test_silence_and_clicks_are_ignored():
    blocks = sound(1, 0.001) + sound(0.06, 0.3) + sound(9, 0.001)
    assert next_utterance(iter(blocks), wait_seconds=8) is None


def test_endless_sound_is_cut():
    found = next_utterance(iter(sound(1, 0.001) + sound(30, 0.2)))
    assert len(found) / 16000 <= 15.1


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("Jarvis, open Notepad.", "open Notepad."),
        ("Hey Jarvis what time is it?", "what time is it?"),
        ("Jervis open YouTube", "open YouTube"),
        ("Jarvis.", ""),
        ("Open Notepad", None),
        ("I told my friend about Jarvis yesterday", None),
        ("", None),
    ],
)
def test_wake_word(text, command):
    assert after_wake_word(text) == command


def test_spoken_form():
    assert spoken_form("# Title\n- **Bold** https://x.com/a [1]") == "Title - Bold 1"
    assert spoken_form("word " * 500).endswith("The rest is on the screen.")


class FakeVoice(Voice):
    """Hears prepared sentences instead of sound."""

    def __init__(self, *heard):
        self.heard, self.said = list(heard), []
        self.speaker = type("Speaker", (), {"say": lambda _, text: self.said.append(text)})()

    def _hear(self, wait_seconds=None):
        return self.heard.pop(0)


def test_listen_ignores_other_speech(capsys):
    voice = FakeVoice("private family talk", None, "Jarvis, open Notepad")
    assert voice.listen() == "open Notepad"
    assert "family" not in capsys.readouterr().out


def test_wake_word_alone_asks_for_the_command():
    voice = FakeVoice("Jarvis", None, "Hey Jarvis", "What time is it?")
    assert voice.listen() == "What time is it?"
    assert voice.said == ["Yes?", "Yes?"]
    assert FakeVoice("Jarvis, goodbye.").listen() == "exit"


@pytest.mark.parametrize(
    ("answer", "allowed"),
    [("Yes.", True), ("Yeah, go ahead", True), ("No", False), ("Yes no wait", False), (None, False), ("Maybe yes", False)],
)
def test_permission_needs_a_clear_yes(answer, allowed):
    context = ToolExecutionContext("s", "web_search", {"query": "x"})
    assert FakeVoice(answer).ask_permission(context) is allowed
