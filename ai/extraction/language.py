"""
ai.extraction.language
----------------------
Script-based language detection for case input. A text is treated as Hindi
when at least HINDI_SHARE_THRESHOLD of its letters are Devanagari. This
catches pure Hindi and mixed Hindi/English FIRs; romanised Hindi (Hinglish)
is not detected and goes through the English path.
"""
import re
import unicodedata
from typing import Dict

HINDI_SHARE_THRESHOLD = 0.30
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def _normalise(text: str) -> str:
    return unicodedata.normalize("NFC", (text or "").replace("\u200c", "").replace("\u200d", ""))


def devanagari_share(text: str) -> float:
    """Devanagari letters / all letters (digits, spaces and punctuation ignored)."""
    letters = [ch for ch in (text or "") if ch.isalpha() or unicodedata.category(ch) in ("Mn", "Mc")]
    if not letters:
        return 0.0
    dev = sum(1 for ch in letters if _DEVANAGARI.match(ch))
    return dev / len(letters)


def detect_language(text: str) -> Dict:
    """{"language": "hi" | "en", "devanagari_share": float}"""
    share = devanagari_share(text)
    return {"language": "hi" if share >= HINDI_SHARE_THRESHOLD else "en",
            "devanagari_share": round(share, 3)}


def is_hindi(text: str) -> bool:
    return detect_language(text)["language"] == "hi"


def normalise_for_match(text: str) -> str:
    """NFC, no ZWJ/ZWNJ, no danda/punctuation, single spaces. For span checks only."""
    t = _normalise(text)
    t = re.sub(r"[।॥|,.;:!?\"'“”‘’()\[\]{}\-–—]", " ", t)
    return " ".join(t.split())
