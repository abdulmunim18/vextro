"""Language identification for Pakistani product reviews.

Reviews on Daraz / PriceOye mix four "languages":
- ``en``        English
- ``roman_ur``  Urdu written in Latin letters ("bohat acha hai")
- ``ur``        Urdu in Arabic script
- ``mixed``     English sentence with Roman Urdu words, or the other way round

Off-the-shelf language detectors label Roman Urdu as English (or Indonesian),
so we use a transparent rule: script detection for Urdu, and a curated list
of high-frequency Roman Urdu function/sentiment words for Roman Urdu. The rule
is evaluated in the experiments report on labelled examples.
"""

from __future__ import annotations

import re
from pathlib import Path


ROMAN_URDU_MARKERS = frozenset(
    """
    hai hain hy tha thi thay hoga hogi hua hui hue huwa raha rahi rahe
    nahi nai nahin nhi nahe
    acha achha accha achi achhi achay ache acchi bura buri bure ghatiya bekar bakwas faltu
    bohat bohot bahut bht buhat boht bhot zabardast kamal behtreen behtareen umda shandar
    kharab khrab kharaab theek thik theekh sahi galat ghalat
    mein mai mujhe mujhy mjhe hum aap apko apka
    ka ki ke ko se sy bhi aur lekin magar kyun kyu kiya kia kya kab
    wala wali walay waly wale diya diye dia mila mili mile milay laga lagi lage
    paisa paise pese paisay wasool wasul qeemat keemat sasta mehnga mehenga
    jaldi dair pohncha pohnchi pohanch
    yaar yar bhai bhae ji jee shukriya shukria meherbani
    asli nakli naqli
    bilkul zaroor zarur shayad sirf sab kuch
    """.split()
)

def _load_vocabulary() -> frozenset[str]:
    """Hand-written core markers + the data-driven list from ``build_language_vocab``."""
    words = set(ROMAN_URDU_MARKERS)
    path = Path(__file__).with_name("roman_urdu_vocab.txt")
    if path.exists():
        words.update(w.strip() for w in path.read_text(encoding="utf-8").splitlines() if w.strip())
    return frozenset(words)


ROMAN_URDU_VOCAB = _load_vocabulary()

_ARABIC_SCRIPT = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_LATIN_WORD = re.compile(r"[a-zA-Z']+")


def detect_language(text: str) -> str:
    """Return one of ``en``, ``roman_ur``, ``ur``, ``mixed`` or ``unknown``."""
    if not text or not text.strip():
        return "unknown"
    arabic_chars = len(_ARABIC_SCRIPT.findall(text))
    latin_words = [w.lower() for w in _LATIN_WORD.findall(text)]
    letters = sum(ch.isalpha() for ch in text) or 1
    if arabic_chars / letters > 0.5:
        return "ur"
    if not latin_words:
        return "ur" if arabic_chars else "unknown"

    ru_hits = sum(1 for w in latin_words if w in ROMAN_URDU_VOCAB)
    share = ru_hits / len(latin_words)
    if arabic_chars and latin_words:
        return "mixed"
    # Mostly Roman Urdu words -> Roman Urdu; some Roman Urdu words inside an
    # otherwise English sentence (code-mixing) -> mixed.
    if share >= 0.45:
        return "roman_ur"
    # Code-mixing needs evidence: an unambiguous core Roman Urdu word ("hai",
    # "lekin", "nahi", ...) or several corpus-derived words. One stray corpus
    # word ("real", "team") inside an English sentence is not enough.
    strong_hits = sum(1 for w in latin_words if w in ROMAN_URDU_MARKERS)
    if len(latin_words) >= 3 and share >= 0.12 and (strong_hits >= 1 or ru_hits >= 3):
        return "mixed"
    return "en"
