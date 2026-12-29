"""Measures how well the agent understands YOUR voice. The recordings stay in data/voice_test.

python -m researchai.voice_test          record the sentences (first time) and compare the models
python -m researchai.voice_test --again  record them again
"""

import re
import sys
import time
import wave
from pathlib import Path

import numpy as np

from researchai.commands import split_request
from researchai.config import DATA_DIR
from researchai.voice import (
    RATE,
    SPEECH_MODELS,
    Microphone,
    after_wake_word,
    learn_background,
    load_transcriber,
    next_utterance,
)

FOLDER = DATA_DIR / "voice_test"
SENTENCES = [
    "Jarvis, open Notepad.",
    "Jarvis, open the browser.",
    "Jarvis, open my calendar.",
    "Jarvis, open my email.",
    "Jarvis, open the units folder.",
    "Jarvis, open Spotify and play music.",
    "Jarvis, close Notepad.",
    "Jarvis, open WhatsApp.",
    "Jarvis, take a screenshot.",
    "Jarvis, what time is it?",
    "Jarvis, set a timer for ten minutes.",
    "Jarvis, remind me to call Rahul at five thirty.",
    "Jarvis, add milk to my shopping list.",
    "Jarvis, turn the volume down.",
    "Jarvis, what is the capital of India?",
]


def meaning(sentence: str) -> str | None:
    """What the agent would do, in a form that ignores spelling differences such as "note pad"."""
    command = after_wake_word(sentence)
    if command is None:
        return None
    command = command.casefold().replace("five thirty", "5:30").replace("ten minutes", "10 minutes")
    steps = [step if isinstance(step, str) else f"{step.name} {step.arguments}" for step in split_request(command)]
    return re.sub(r"[\W_]|\b(the|my)\b", "", " ".join(steps))


def record() -> None:
    microphone = Microphone()
    print("Stay quiet for a second...")
    background = learn_background(microphone)
    FOLDER.mkdir(parents=True, exist_ok=True)
    for number, sentence in enumerate(SENTENCES, 1):
        sound = None
        while sound is None:
            print(f'{number}/{len(SENTENCES)}  Say: "{sentence}"')
            sound = next_utterance(microphone.blocks(), 15, background)
            if sound is None:
                print("I heard nothing. Speak a little louder.")
        save(FOLDER / f"{number}.wav", sound)


def save(file: Path, sound: np.ndarray) -> None:
    with wave.open(str(file), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        output.writeframes((np.clip(sound, -1, 1) * 32767).astype(np.int16).tobytes())


def load(file: Path) -> np.ndarray:
    with wave.open(str(file)) as recording:
        data = recording.readframes(recording.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768


def compare(folder: Path, sentences: list[str], models: list[str]) -> dict[str, int]:
    """Print every mistake, and return how many sentences each model understood."""
    sounds = [load(folder / f"{number}.wav") for number in range(1, len(sentences) + 1)]
    results = {}
    for model in models:
        print(f"\n{model}")
        transcribe = load_transcriber(model)
        start = time.perf_counter()
        heard = [transcribe(sound).strip() for sound in sounds]
        seconds = (time.perf_counter() - start) / len(sounds)
        wrong = [pair for pair in zip(sentences, heard, strict=True) if meaning(pair[0]) != meaning(pair[1])]
        for sentence, text in wrong:
            print(f"  said:  {sentence}\n  heard: {text}")
        results[model] = len(sentences) - len(wrong)
        print(f"  understood {results[model]} of {len(sentences)}, {seconds:.1f} seconds each")
    return results


def main() -> int:
    if "--again" in sys.argv or not (FOLDER / f"{len(SENTENCES)}.wav").exists():
        try:
            record()
        except Exception as error:  # the audio library raises many different errors
            print(f"Recording failed: {error}")
            return 1
    compare(FOLDER, SENTENCES, list(SPEECH_MODELS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
