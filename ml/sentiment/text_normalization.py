"""Text cleaning and Roman Urdu spelling normalization for review sentiment.

Pakistani reviews mix English, Roman Urdu and Urdu script. Roman Urdu has no
standard spelling ("nahi", "nhi", "nai"), so the same word reaches a model as
several unrelated tokens. ``normalize_roman_urdu`` maps frequent variants to
one form. The map is deliberately small and unambiguous: a variant that is also
an English word (for example "he" or "main") is left alone.

``clean_text`` removes HTML, links and control characters. It keeps emoji,
punctuation and negation words because they carry sentiment.
"""

from __future__ import annotations

import re
import unicodedata

from sentiment.prepare import clean_review_text

_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_ZERO_WIDTH = re.compile("[​-‏﻿]")
_REPEATED_PUNCTUATION = re.compile(r"([!?.,])\1{2,}")
# PriceOye appends its own reply to the buyer's text ("Dear Valued Customer, ...").
_STORE_REPLY = re.compile(r"\bdear\s+(?:valued\s+)?customer\s*,.*$", re.IGNORECASE | re.DOTALL)
_ELONGATED = re.compile(r"([a-z])\1{2,}", re.IGNORECASE)
_LATIN_WORD = re.compile(r"[a-z']+")

_VARIANTS: dict[str, tuple[str, ...]] = {
    "nahi": ("nahin", "nhi", "nai", "nahe", "nahii", "nhii", "nahee"),
    "bohat": ("bohot", "bahut", "bahot", "bht", "bhot", "boht", "buhat", "buhut", "bohut", "bhut"),
    "acha": ("achha", "accha", "achaa", "acchaa", "achcha", "achchha"),
    "achi": ("achhi", "acchi", "achee", "achii"),
    "ache": ("achay", "achhe", "achhay", "acche", "acchay"),
    "theek": ("thik", "theekh", "thek", "teek", "thkk"),
    "kharab": ("khrab", "kharaab", "khraab", "kharb"),
    "zabardast": ("zbrdst", "zabrdast", "zabardsat", "zaberdast", "zberdast"),
    "behtreen": ("behtareen", "behtrin", "bhtreen", "behtreeen", "behtaren"),
    "bekar": ("bekaar", "baikar", "bekr"),
    "bakwas": ("bakwaas", "bakwass"),
    "lekin": ("laikin", "lakin", "lkn", "lekn"),
    "qeemat": ("keemat", "kimat", "qimat", "keemt"),
    "mehnga": ("mehenga", "mahnga", "mehnaga"),
    "shukriya": ("shukria", "shukrya", "shukryia"),
    "hain": ("hein", "hn"),
    "hai": ("hy", "hay"),
    "kyun": ("kyu", "kiun", "kiyun"),
    "pasand": ("psnd", "pasnd"),
    "wala": ("walla",),
    "mazay": ("mazy", "maze"),
}
ROMAN_URDU_VARIANTS: dict[str, str] = {
    variant: canonical
    for canonical, variants in _VARIANTS.items()
    for variant in variants
}


def clean_text(raw: object) -> str:
    """Return the buyer's own words with markup and noise removed."""

    text = clean_review_text(raw)
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = _ZERO_WIDTH.sub("", text)
    text = _URL.sub(" ", text)
    text = _REPEATED_PUNCTUATION.sub(r"\1\1", text)
    stripped = _STORE_REPLY.sub("", text).strip()
    return " ".join((stripped or text).split())


def normalize_roman_urdu(text: str) -> str:
    """Lower-case, shorten stretched letters and unify common spellings."""

    lowered = _ELONGATED.sub(r"\1\1", str(text).lower())
    return _LATIN_WORD.sub(
        lambda match: ROMAN_URDU_VARIANTS.get(match.group(0), match.group(0)),
        lowered,
    )


def duplicate_key(text: str) -> str:
    """Identity used to keep copies of one comment out of different splits.

    Case, punctuation, stretched letters and spelling variants are ignored, so
    "Bohot achaaa!!" and "bohat acha" count as the same comment.
    """

    normalized = normalize_roman_urdu(clean_text(text))
    collapsed = re.sub(r"[\W_]+", " ", normalized).strip()
    return collapsed or str(text).strip()
