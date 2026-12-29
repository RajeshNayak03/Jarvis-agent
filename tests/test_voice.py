"""Voice tests with artificial sound. The microphone is never used."""

import queue
import threading
from collections import deque

import numpy as np
import pytest

from researchai.agent.policy import ToolExecutionContext
from researchai.voice import BLOCK, Microphone, Voice, after_wake_word, next_utterance, spoken_form


def sound(seconds, volume):
    noise = np.random.default_rng(1).normal(0, volume, int(seconds * 16000) // BLOCK * BLOCK)
    return list(noise.astype(np.float32).reshape(-1, BLOCK))


@pytest.mark.parametrize("background", [0.0, 0.003, 0.02])
def test_speech_is_cut_out_of_background(background):
    blocks = sound(2, background) + sound(1.5, 0.2) + sound(2, background)
    learned = deque([background] * 33, maxlen=100)  # as learn_background does at the start
    found = next_utterance(iter(blocks), recent=learned)
    assert 1.5 <= len(found) / 16000 <= 3


@pytest.mark.parametrize("volume", [0.015, 0.1])
def test_speaking_at_once_is_heard_every_time(volume):
    background = deque(maxlen=100)
    for _ in range(4):
        blocks = sound(1.5, volume) + sound(2, 0.002)
        assert len(next_utterance(iter(blocks), recent=background)) / 16000 <= 3


def test_steady_noise_blocks_listening_only_once():
    background = deque(maxlen=100)
    next_utterance(iter(sound(20, 0.02)), recent=background)  # a fan is mistaken for speech
    blocks = sound(2, 0.02) + sound(1.5, 0.2) + sound(2, 0.02)
    assert len(next_utterance(iter(blocks), recent=background)) / 16000 <= 3


def test_speech_ends_although_music_started():
    blocks = sound(1, 0.001) + sound(1.5, 0.2) + sound(12, 0.02)
    assert len(next_utterance(iter(blocks))) / 16000 <= 3


def test_dead_microphone_is_reopened(monkeypatch):
    microphone = Microphone.__new__(Microphone)
    microphone._blocks, microphone.muted = queue.Queue(), threading.Event()
    monkeypatch.setattr("researchai.voice.MICROPHONE_SILENT_SECONDS", 1)
    monkeypatch.setattr(microphone, "_reconnect", lambda: microphone._blocks.put("sound"), raising=False)
    assert next(microphone.blocks()) == "sound"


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

    def _hear(self, wait_seconds=None, forget=True):
        return self.heard.pop(0)


def test_listen_ignores_other_speech(capsys):
    voice = FakeVoice("private family talk", None, "Jarvis, open Notepad")
    assert voice.listen() == "open Notepad"
    printed = capsys.readouterr().out
    assert "family" not in printed
    assert "did not start with" in printed


def test_wake_word_alone_asks_for_the_command():
    voice = FakeVoice("Jarvis", None, "Hey Jarvis", "What time is it?")
    assert voice.listen() == "What time is it?"
    assert voice.said == ["Yes?", "Yes?"]
    assert FakeVoice("Jarvis, goodbye.").listen() == "exit"


def test_after_a_command_the_wake_word_is_optional():
    voice = FakeVoice("Jarvis, open Notepad", "What time is it?", "Jarvis, open Word", "Jarvis", "read my notes")
    assert [voice.listen() for _ in range(4)] == ["open Notepad", "What time is it?", "open Word", "read my notes"]
    assert voice.said == ["Yes?"]


@pytest.mark.parametrize("nothing", [None, "", "Thank you.", "[Music]", "(upbeat music)", "Jarvis."])
def test_without_a_follow_up_the_wake_word_is_needed_again(nothing):
    extra = [None] if nothing == "Jarvis." else []  # no answer to "Yes?"
    voice = FakeVoice("Jarvis, open Notepad", nothing, *extra, "private talk", "Jarvis, open Word")
    assert [voice.listen(), voice.listen()] == ["open Notepad", "open Word"]


@pytest.mark.parametrize(
    ("answer", "allowed"),
    [("Yes.", True), ("Yeah, go ahead", True), ("No", False), ("Yes no wait", False), (None, False), ("Maybe yes", False)],
)
def test_permission_needs_a_clear_yes(answer, allowed):
    context = ToolExecutionContext("s", "web_search", {"query": "x"})
    assert FakeVoice(answer).ask_permission(context) is allowed


def test_music_is_not_taken_as_the_next_command():
    voice = FakeVoice("Jarvis, play music", "some song lyrics", "Jarvis, pause")
    assert [voice.listen(), voice.listen()] == ["play music", "pause"]


def test_voice_test_counts_what_was_understood(tmp_path, monkeypatch, capsys):
    from researchai import voice_test

    for number in (1, 2, 3):
        voice_test.save(tmp_path / f"{number}.wav", np.full(1600, 0.5, dtype=np.float32))
    assert abs(voice_test.load(tmp_path / "1.wav")[0] - 0.5) < 0.001
    heard = iter(["Jarvis, open note pad", "Jarvis, open the path.", "open WhatsApp"])
    monkeypatch.setattr(voice_test, "load_transcriber", lambda model: lambda sound: next(heard))
    sentences = ["Jarvis, open Notepad.", "Jarvis, open Notepad.", "Jarvis, open WhatsApp."]
    assert voice_test.compare(tmp_path, sentences, ["x"]) == {"x": 1}
    assert "the path" in capsys.readouterr().out


def test_second_copy_is_noticed():
    from researchai.voice import is_only_copy

    assert is_only_copy("ResearchAI test")
    assert not is_only_copy("ResearchAI test")


def test_autostart_on_and_off(tmp_path, monkeypatch):
    from researchai import autostart

    monkeypatch.setattr(autostart, "STARTUP_FILE", tmp_path / "Jarvis.cmd")
    autostart.main(["on"])
    assert "-m researchai.voice" in (tmp_path / "Jarvis.cmd").read_text(encoding="utf-8")
    autostart.main(["off"])
    autostart.main(["off"])
    assert not (tmp_path / "Jarvis.cmd").exists()
    assert "100%% me" in autostart.script("python", tmp_path / "100% me")


def test_recording_rejects_silence_faint_voices_and_wrong_takes(tmp_path, monkeypatch):
    from researchai import voice_test

    good = np.concatenate(sound(1, 0.1))
    takes = iter([None, np.concatenate(sound(1, 0.01)), good, good])
    answers = iter([False, True])
    monkeypatch.setattr(voice_test, "SENTENCES", ["Jarvis, open Notepad."])
    monkeypatch.setattr(voice_test, "FOLDER", tmp_path)
    monkeypatch.setattr(voice_test, "Microphone", lambda: type("Mic", (), {"blocks": lambda self: iter(())})())
    monkeypatch.setattr(voice_test, "next_utterance", lambda *args: next(takes))
    monkeypatch.setattr(voice_test, "confirm", lambda microphone, take: next(answers))
    voice_test.record()
    assert next(takes, "all used") == "all used"
    assert len(voice_test.load(tmp_path / "1.wav")) == len(good)
