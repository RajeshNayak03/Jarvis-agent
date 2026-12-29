"""Voice control: say "Jarvis" and a command. Speech is processed on this computer only."""

import base64
import ctypes
import difflib
import os
import queue
import re
import subprocess
import sys
import threading
from collections import deque
from collections.abc import Iterator
from itertools import islice

import numpy as np

from researchai.agent.policy import ToolExecutionContext
from researchai.main import run_session

WAKE_WORD = "jarvis"
# Compare them on your own voice with: python -m researchai.voice_test
SPEECH_MODELS = ("whisper-base", "nemo-parakeet-tdt-0.6b-v2")
SPEECH_MODEL = "whisper-base"
RATE = 16_000  # sound samples per second, which the speech model expects
BLOCK = 480  # 30 milliseconds
START_BLOCKS = 4  # about 0.1 seconds of sound starts a recording
SILENCE_BLOCKS = 27  # about 0.8 seconds of silence ends it
BEFORE_BLOCKS = 12  # keep a little sound from before the start, so the first word is not cut
MAX_BLOCKS = 500  # 15 seconds
LEARN_BLOCKS = 10  # with fewer than this, the usual background is not known yet
MIN_LEVEL = 0.008  # quieter than this is never speech
REPLY_SECONDS = 8  # how long to wait after "Yes?", a yes/no question or a finished command
# The speech model often writes these for noise, so without the wake word they are not commands.
NOISE_TEXTS = {"", "you", "thank you", "thanks", "thanks for watching", "thank you for watching", "bye", "okay"}
MAX_SPOKEN_CHARACTERS = 700
MAX_SPEAKING_SECONDS = 90  # after this the Windows voice is stuck and is restarted
MICROPHONE_SILENT_SECONDS = 3  # a working microphone always sends sound, even in a quiet room

SPEAK_SCRIPT = """
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
while ($null -ne ($line = [Console]::In.ReadLine())) {
    $voice.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line)))
    [Console]::Out.WriteLine('done')
}
"""


def loudness_of(block: np.ndarray) -> float:
    return float(np.sqrt(np.mean(block**2)))


def next_utterance(
    blocks: Iterator[np.ndarray],
    wait_seconds: float | None = None,
    recent: deque[float] | None = None,
) -> np.ndarray | None:
    """Return the next piece of speech, or None if nobody speaks in time.

    `recent` holds the background loudness. Pass the same one each time: without it, somebody who
    speaks at once is mistaken for the background and never heard.
    """
    recent = deque(maxlen=100) if recent is None else recent  # about 3 seconds
    before: deque[np.ndarray] = deque(maxlen=BEFORE_BLOCKS)
    speech: list[np.ndarray] = []
    loud = quiet = waited = 0
    level = MIN_LEVEL
    peak = 0.0
    for block in blocks:
        loudness = loudness_of(block)
        if not speech:
            # Speech must be clearly louder than the usual background.
            background = float(np.percentile(recent, 20)) if len(recent) >= LEARN_BLOCKS else 0.0
            level = max(MIN_LEVEL, 2.5 * background)
            recent.append(loudness)
            before.append(block)
            loud = loud + 1 if loudness > level else 0
            waited += 1
            if loud >= START_BLOCKS:
                speech, quiet = list(before), 0
                for _ in range(min(START_BLOCKS, len(recent))):
                    recent.pop()  # this was speech, not background
            elif wait_seconds is not None and waited * BLOCK / RATE > wait_seconds:
                return None
            continue
        speech.append(block)
        peak = max(peak, loudness)
        # Compared with the voice too, so music that starts meanwhile does not hide the end.
        quiet = quiet + 1 if loudness < max(level * 0.7, peak * 0.15) else 0
        if quiet >= SILENCE_BLOCKS or len(speech) >= MAX_BLOCKS:
            # The end is background: either silence, or steady noise that was mistaken for speech.
            recent.extend(loudness_of(end) for end in speech[-SILENCE_BLOCKS:])
            return np.concatenate(speech)
    return None


def learn_background(microphone: "Microphone") -> deque[float]:
    """Listen for a second, so a noisy room is not mistaken for speech."""
    return deque((loudness_of(block) for block in islice(microphone.blocks(), 33)), maxlen=100)


def after_wake_word(text: str) -> str | None:
    """The command after the wake word, or None if the sentence does not start with it."""
    words = text.split()
    for i, word in enumerate(words[:3]):
        heard = re.sub(r"\W", "", word.casefold().removesuffix("'s"))
        if difflib.SequenceMatcher(None, heard, WAKE_WORD).ratio() >= 0.8:
            return " ".join(words[i + 1 :]).strip(" ,.!?-") and " ".join(words[i + 1 :])
    return None


def spoken_form(text: str) -> str:
    """Remove what is only useful on a screen."""
    text = re.sub(r"https?://\S+", "", text)
    text = " ".join(re.sub(r"[*#`_|>\[\]]", " ", text).split())
    if len(text) > MAX_SPOKEN_CHARACTERS:
        text = text[:MAX_SPOKEN_CHARACTERS].rsplit(" ", 1)[0] + ". The rest is on the screen."
    return text


class Microphone:
    def __init__(self) -> None:
        self._blocks: queue.Queue[np.ndarray] = queue.Queue()
        self.muted = threading.Event()  # set while the agent speaks, so it does not hear itself
        self._open()

    def _open(self) -> None:
        import sounddevice

        self._stream = sounddevice.InputStream(
            samplerate=RATE, channels=1, blocksize=BLOCK, dtype="float32", callback=self._receive
        )
        self._stream.start()

    def _receive(self, data, _frames, _time, _status) -> None:
        if not self.muted.is_set():
            self._blocks.put(data[:, 0].copy())

    def blocks(self, forget: bool = True) -> Iterator[np.ndarray]:
        while forget and not self._blocks.empty():  # sound from while we were busy
            self._blocks.get_nowait()
        silent = 0
        while True:
            try:
                yield self._blocks.get(timeout=1)
                silent = 0
            except queue.Empty:  # waiting only 1 second also lets Ctrl+C through
                silent = 0 if self.muted.is_set() else silent + 1
                if silent >= MICROPHONE_SILENT_SECONDS:
                    silent = 0
                    self._reconnect()

    def _reconnect(self) -> None:
        print("The microphone stopped sending sound. Reconnecting.")
        try:
            self._stream.close()
            self._open()
        except Exception as error:  # the audio library raises many different errors
            print(f"Warning: the microphone is not available: {error}")


class Speaker:
    """Speaks with the voice built into Windows."""

    def __init__(self, muted: threading.Event) -> None:
        self._muted = muted
        self._lock = threading.Lock()  # a reminder must not talk over an answer
        self._process = self._start()

    def _start(self) -> subprocess.Popen:
        return subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-Command", SPEAK_SCRIPT],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )

    def say(self, text: str) -> None:
        text = spoken_form(text)
        if not text:
            return
        with self._lock:
            self._muted.set()
            if self._process.poll() is not None:
                self._process = self._start()
            # A stuck voice would otherwise keep the microphone off forever.
            limit = threading.Timer(MAX_SPEAKING_SECONDS, self._process.kill)
            limit.daemon = True
            limit.start()
            try:
                # Sent as encoded data, so nothing in the text can run as a command.
                self._process.stdin.write(base64.b64encode(text.encode()).decode() + "\n")
                self._process.stdin.flush()
                self._process.stdout.readline()
            except OSError as error:
                print(f"Warning: cannot speak: {error}")
            finally:
                limit.cancel()
                self._muted.clear()


class Voice:
    _follow_up = False  # True after a command: the next one needs no wake word

    def __init__(self, microphone, speaker, transcribe) -> None:
        self.microphone = microphone
        self.speaker = speaker
        self.transcribe = transcribe
        self.background: deque[float] = deque(maxlen=100)

    def _hear(self, wait_seconds: float | None = None, forget: bool = True) -> str | None:
        sound = next_utterance(self.microphone.blocks(forget), wait_seconds, self.background)
        return None if sound is None else self.transcribe(sound).strip()

    def listen(self, _prompt: str = "") -> str:
        """Return the next command. Speech that is not a command is forgotten, not stored."""
        command = (self._next_without_wake_word() if self._follow_up else None) or self._wait_for_wake_word()
        # After starting music, the song itself would be taken as the next command.
        self._follow_up = not re.search(r"\b(play|music|songs?|spotify|youtube)\b", command.casefold())
        print(f"You: {command}")
        if re.fullmatch(r"(?:good ?bye|exit|quit|stop listening|shut down)", command.strip(" .!?").casefold()):
            return "exit"
        return command

    def _next_without_wake_word(self) -> str | None:
        print(f'Listening for {REPLY_SECONDS} seconds. You do not need to say "{WAKE_WORD.title()}".')
        heard = self._hear(REPLY_SECONDS) or ""
        command = after_wake_word(heard)
        if command is not None:
            return command or self._ask_for_command()
        words = re.sub(r"\[.*?\]|\(.*?\)|[^\w\s]", "", heard).casefold()  # "[Music]" is not speech
        return None if " ".join(words.split()) in NOISE_TEXTS else heard

    def _ask_for_command(self) -> str | None:
        self.speaker.say("Yes?")
        return self._hear(REPLY_SECONDS)

    def _wait_for_wake_word(self) -> str:
        print(f'Listening. Say "{WAKE_WORD.title()}" and then your command.')
        forget = True
        while True:
            heard = self._hear(forget=forget)
            forget = False  # keep what is said while an ignored sentence is being converted
            command = after_wake_word(heard or "")
            if command is None:
                if heard:  # the words stay private, but the user must know why nothing happened
                    print(f'(I heard speech, but it did not start with "{WAKE_WORD.title()}".)')
                continue
            if command := command or self._ask_for_command():
                return command

    def ask_permission(self, context: ToolExecutionContext) -> bool:
        details = ", ".join(str(value) for value in context.arguments.values())
        question = f"I want to use {context.tool_name.replace('_', ' ')} with: {details}. Yes or no?"
        print(f"{question}\n(Private text was read in this chat, so check that this contains none.)")
        allowed = self.confirm(question)
        print("Allowed." if allowed else "Not allowed.")
        return allowed

    def confirm(self, question: str) -> bool:
        """Ask aloud. Only a clear yes counts."""
        self.speaker.say(question)
        words = re.findall(r"[a-z]+", (self._hear(REPLY_SECONDS) or "").casefold())
        return bool(words) and words[0] in {"yes", "yeah", "yep"} and "no" not in words


def load_transcriber(name: str = SPEECH_MODEL):
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # the faster download method got stuck at 0 bytes
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    import onnx_asr
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.log_severity_level = 3  # hide technical notices
    model = onnx_asr.load_model(name, quantization="int8", sess_options=options)
    model.recognize(np.zeros(RATE, dtype=np.float32), sample_rate=RATE)  # the first use is slow
    # Without a language, Whisper guesses one, and quiet English became Urdu or Turkish.
    return lambda sound: model.recognize(sound, sample_rate=RATE, language="en")


def is_only_copy(name: str = "ResearchAI voice agent") -> bool:
    """False if the voice agent is already running. Windows releases the name when it stops."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW(None, False, name)  # stays open on purpose, until the program ends
    return ctypes.get_last_error() != 183  # 183 means that the name already exists


def main() -> int:
    if not is_only_copy():
        print("Jarvis is already running. Look for its window in the taskbar.")
        return 0
    print("Loading the speech model. The first time, this downloads about 100 MB.")
    try:
        transcribe = load_transcriber()
        microphone = Microphone()
    except Exception as error:  # the audio and model libraries raise many different errors
        print(f"Voice could not start: {error}")
        print("Check the microphone in Windows Settings > Privacy & security > Microphone.")
        return 1
    speaker = Speaker(microphone.muted)
    voice = Voice(microphone, speaker, transcribe)
    voice.background = learn_background(microphone)
    speaker.say(f"I am ready. Say {WAKE_WORD}, and then your command.")

    def ask(question: str) -> bool:
        print(question)
        return voice.confirm(question)

    return run_session(voice.listen, speaker.say, voice.ask_permission, choose=lambda store: None, confirm=ask)


if __name__ == "__main__":
    sys.exit(main())
