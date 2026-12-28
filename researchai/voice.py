"""Voice control: say "Jarvis" and a command. Speech is processed on this computer only."""

import base64
import difflib
import os
import queue
import re
import subprocess
import sys
import threading
from collections import deque
from collections.abc import Iterator

import numpy as np

from researchai.agent.policy import ToolExecutionContext
from researchai.main import run_session

WAKE_WORD = "jarvis"
RATE = 16_000  # sound samples per second, which the speech model expects
BLOCK = 480  # 30 milliseconds
START_BLOCKS = 4  # about 0.1 seconds of sound starts a recording
SILENCE_BLOCKS = 27  # about 0.8 seconds of silence ends it
BEFORE_BLOCKS = 12  # keep a little sound from before the start, so the first word is not cut
MAX_BLOCKS = 500  # 15 seconds
MIN_LEVEL = 0.008  # quieter than this is never speech
REPLY_SECONDS = 8  # how long to wait after "Yes?" or a yes/no question
MAX_SPOKEN_CHARACTERS = 700

SPEAK_SCRIPT = """
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
while ($null -ne ($line = [Console]::In.ReadLine())) {
    $voice.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line)))
    [Console]::Out.WriteLine('done')
}
"""


def next_utterance(blocks: Iterator[np.ndarray], wait_seconds: float | None = None) -> np.ndarray | None:
    """Return the next piece of speech, or None if nobody speaks in time."""
    before: deque[np.ndarray] = deque(maxlen=BEFORE_BLOCKS)
    recent: deque[float] = deque(maxlen=100)  # loudness over the last 3 seconds
    speech: list[np.ndarray] = []
    loud = quiet = waited = 0
    level = MIN_LEVEL
    for block in blocks:
        loudness = float(np.sqrt(np.mean(block**2)))
        if not speech:
            recent.append(loudness)
            # Speech must be clearly louder than the usual background.
            level = max(MIN_LEVEL, 3 * float(np.percentile(recent, 20)))
            before.append(block)
            loud = loud + 1 if loudness > level else 0
            waited += 1
            if loud >= START_BLOCKS:
                speech, quiet = list(before), 0
            elif wait_seconds is not None and waited * BLOCK / RATE > wait_seconds:
                return None
            continue
        speech.append(block)
        quiet = quiet + 1 if loudness < level * 0.7 else 0
        if quiet >= SILENCE_BLOCKS or len(speech) >= MAX_BLOCKS:
            return np.concatenate(speech)
    return None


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
        import sounddevice

        self._blocks: queue.Queue[np.ndarray] = queue.Queue()
        self.muted = threading.Event()  # set while the agent speaks, so it does not hear itself
        self._stream = sounddevice.InputStream(
            samplerate=RATE, channels=1, blocksize=BLOCK, dtype="float32", callback=self._receive
        )
        self._stream.start()

    def _receive(self, data, _frames, _time, _status) -> None:
        if not self.muted.is_set():
            self._blocks.put(data[:, 0].copy())

    def blocks(self) -> Iterator[np.ndarray]:
        while not self._blocks.empty():  # forget sound from while we were busy
            self._blocks.get_nowait()
        while True:
            try:
                yield self._blocks.get(timeout=1)
            except queue.Empty:
                continue  # muted; also lets Ctrl+C through


class Speaker:
    """Speaks with the voice built into Windows."""

    def __init__(self, muted: threading.Event) -> None:
        self._muted = muted
        self._lock = threading.Lock()  # a reminder must not talk over an answer
        self._process = subprocess.Popen(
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
            try:
                # Sent as encoded data, so nothing in the text can run as a command.
                self._process.stdin.write(base64.b64encode(text.encode()).decode() + "\n")
                self._process.stdin.flush()
                self._process.stdout.readline()
            except OSError as error:
                print(f"Warning: cannot speak: {error}")
            finally:
                self._muted.clear()


class Voice:
    def __init__(self, microphone, speaker, transcribe) -> None:
        self.microphone = microphone
        self.speaker = speaker
        self.transcribe = transcribe

    def _hear(self, wait_seconds: float | None = None) -> str | None:
        sound = next_utterance(self.microphone.blocks(), wait_seconds)
        return None if sound is None else self.transcribe(sound).strip()

    def listen(self, _prompt: str = "") -> str:
        """Wait for the wake word and return the command. Other speech is forgotten, not stored."""
        print(f'Listening. Say "{WAKE_WORD.title()}" and then your command.')
        while True:
            command = after_wake_word(self._hear() or "")
            if command is None:
                continue
            if not command:
                self.speaker.say("Yes?")
                command = self._hear(REPLY_SECONDS)
                if not command:
                    continue
            print(f"You: {command}")
            if re.fullmatch(r"(?:good ?bye|exit|quit|stop listening|shut down)", command.strip(" .!?").casefold()):
                return "exit"
            return command

    def ask_permission(self, context: ToolExecutionContext) -> bool:
        details = ", ".join(str(value) for value in context.arguments.values())
        question = f"I want to use {context.tool_name.replace('_', ' ')} with: {details}. Yes or no?"
        print(f"{question}\n(Private text was read in this chat, so check that this contains none.)")
        self.speaker.say(question)
        words = re.findall(r"[a-z]+", (self._hear(REPLY_SECONDS) or "").casefold())
        allowed = bool(words) and words[0] in {"yes", "yeah", "yep"} and "no" not in words
        print("Allowed." if allowed else "Not allowed.")
        return allowed


def load_transcriber():
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    import onnx_asr
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.log_severity_level = 3  # hide technical notices
    model = onnx_asr.load_model("whisper-base", quantization="int8", sess_options=options)
    model.recognize(np.zeros(RATE, dtype=np.float32), sample_rate=RATE)  # the first use is slow
    return lambda sound: model.recognize(sound, sample_rate=RATE)


def main() -> int:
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
    speaker.say(f"I am ready. Say {WAKE_WORD}, and then your command.")
    return run_session(voice.listen, speaker.say, voice.ask_permission, choose=lambda store: None)


if __name__ == "__main__":
    sys.exit(main())
