"""Language identification.

Two tiers:
  * a fast offline script/marker heuristic used for routing and for labelling
    segments when the model does not return a language, and
  * Gemini itself, which is authoritative for mixed-language (code-switching)
    content and for the final call language.

Never we claim native-level accuracy: the heuristic only separates scripts and
common Hinglish markers, so confidence values are attached to every result.
"""
from __future__ import annotations

import re

SUPPORTED_LANGUAGES = {
    "en": "English",
    "hi": "Hindi",
    "bn": "Bengali",
    "ta": "Tamil",
    "te": "Telugu",
    "kn": "Kannada",
    "ml": "Malayalam",
    "mr": "Marathi",
    "gu": "Gujarati",
    "pa": "Punjabi",
    "ur": "Urdu",
}

_SCRIPT_RANGES: list[tuple[int, int, str]] = [
    (0x0900, 0x097F, "hi"),  # Devanagari
    (0x0980, 0x09FF, "bn"),  # Bengali
    (0x0A00, 0x0A7F, "pa"),  # Gurmukhi
    (0x0A80, 0x0AFF, "gu"),  # Gujarati
    (0x0B80, 0x0BFF, "ta"),  # Tamil
    (0x0C00, 0x0C7F, "te"),  # Telugu
    (0x0C80, 0x0CFF, "kn"),  # Kannada
    (0x0D00, 0x0D7F, "ml"),  # Malayalam
    (0x0600, 0x06FF, "ur"),  # Arabic script (Urdu)
]

_HINGLISH = {
    "hai", "hain", "kya", "nahi", "nahin", "mujhe", "aap", "kaise", "theek",
    "karo", "karna", "bata", "bataye", "haan", "ji", "acha", "bhai", "kal",
    "aaj", "paisa", "samay", "baat", "kripya", "dhanyavad", "shukriya",
}

_TOKEN = re.compile(r"[A-Za-z\u0600-\u06FF\u0900-\u0DFF]+")


def detect_language(text: str, default: str = "en") -> tuple[str, float]:
    """Return (language_code, confidence 0..1)."""
    if not text or not text.strip():
        return default, 0.0

    script_hits: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        for lo, hi, lang in _SCRIPT_RANGES:
            if lo <= cp <= hi:
                script_hits[lang] = script_hits.get(lang, 0) + 1
                break

    tokens = [t.lower() for t in _TOKEN.findall(text)]
    latin_tokens = [t for t in tokens if t.isascii()]
    hinglish_hits = sum(1 for t in latin_tokens if t in _HINGLISH)

    if script_hits:
        lang, count = max(script_hits.items(), key=lambda kv: kv[1])
        total = max(1, len(text))
        return lang, min(0.95, 0.45 + count / total)

    if latin_tokens:
        if hinglish_hits and hinglish_hits / max(1, len(latin_tokens)) >= 0.2:
            return "hi", round(min(0.8, 0.35 + hinglish_hits / len(latin_tokens)), 2)
        return "en", 0.6
    return default, 0.2


def detect_mixed(text: str) -> list[str]:
    """Scripts/languages observed in one utterance — used for code-switching."""
    found: list[str] = []
    for ch in text:
        cp = ord(ch)
        for lo, hi, lang in _SCRIPT_RANGES:
            if lo <= cp <= hi:
                if lang not in found:
                    found.append(lang)
                break
    if re.search(r"[A-Za-z]", text) and "en" not in found:
        found.append("en")
    return found
