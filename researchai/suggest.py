"""Finds what the user probably meant when a name was misheard: "node bag" -> "Notepad"."""

import re
from collections.abc import Iterable
from difflib import SequenceMatcher

# Letters that sound alike become the same letter, and vowels are dropped.
SOUNDS = [("ph", "f"), ("ck", "k"), ("x", "ks"), ("tion", "sn"), ("sh", "s"), ("ch", "k"), ("th", "t")]
LETTERS = str.maketrans("bdgcqzvj", "ptkkksfk", "aeiouwhy")
MIN_SCORE = 0.6


def sound_key(text: str) -> str:
    text = re.sub(r"[^a-z0-9]", "", text.casefold())
    for letters, sound in SOUNDS:
        text = text.replace(letters, sound)
    return re.sub(r"(.)\1+", r"\1", text.translate(LETTERS))


def similarity(a: str, b: str) -> float:
    letters = SequenceMatcher(None, a.casefold(), b.casefold()).ratio()
    keys = sound_key(a), sound_key(b)
    score = 0.6 * SequenceMatcher(None, *keys).ratio() + 0.4 * letters
    return score if min(map(len, keys)) > 2 else 0.9 * score  # two sounds are weak evidence


def best_match(heard: str, names: Iterable[str]) -> str | None:
    """The most similar name, or None if nothing is close. Always ask the user before using it."""
    scores = {}
    for name in names:
        # Compare one word with single words too, so "krome" finds "Google Chrome".
        parts = name.split() if " " not in heard else []
        words = [0.95 * similarity(heard, word) for word in parts if len(word) > 3]
        scores[name] = max(similarity(heard, name), *words, 0)
    best = max(scores, key=scores.get, default=None)
    return best if best is not None and scores[best] >= MIN_SCORE else None
