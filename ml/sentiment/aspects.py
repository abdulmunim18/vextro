"""Aspect sentiment for quality, shipping, and durability.

No aspect-labelled review set exists for this project. This module does not
train an aspect model and does not report supervised aspect accuracy.

A clause is kept for an aspect only when its wording mentions that aspect, in
English or Roman Urdu. The review sentiment model then classifies that clause,
so one review can carry different sentiments for different aspects. An aspect
with no mention is ``not_mentioned`` and its confidence is null.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping

ASPECTS = ("quality", "shipping", "durability")
NOT_MENTIONED = "not_mentioned"

QUALITY_PATTERNS = (
    re.compile(r"\bquality\b", re.IGNORECASE),
    re.compile(r"\bdisplay\b", re.IGNORECASE),
    re.compile(r"\bscreen\b", re.IGNORECASE),
    re.compile(r"\bcamera\b", re.IGNORECASE),
    re.compile(r"\bbuild\b", re.IGNORECASE),
    re.compile(r"\bdesign\b", re.IGNORECASE),
    re.compile(r"\blooks?\b", re.IGNORECASE),
    re.compile(r"\bspeakers?\b", re.IGNORECASE),
    re.compile(r"\bperformance\b", re.IGNORECASE),
    re.compile(r"\bpicture\b", re.IGNORECASE),
    re.compile(r"\bphotos?\b", re.IGNORECASE),
    # Roman Urdu and common misspellings
    re.compile(r"\b(?:qualty|qulity|quailty|quaility|qualiti|qlty|kwality|qwality)\b", re.IGNORECASE),
    re.compile(r"\b(?:mayar|mayaar|meyar|miyar)\b", re.IGNORECASE),
    re.compile(r"\b(?:camra|kemra|disply|dsplay|finishing)\b", re.IGNORECASE),
    re.compile(r"\b(?:awaz|awaaz|aawaz)\b", re.IGNORECASE),
    re.compile(r"\b(?:tasveer|tasweer|taswir|tasvir)\b", re.IGNORECASE),
    re.compile(r"\bbattery (?:backup|timing)\b", re.IGNORECASE),
)
SHIPPING_PATTERNS = (
    re.compile(r"\bshipping\b", re.IGNORECASE),
    re.compile(r"\bdelivery\b", re.IGNORECASE),
    re.compile(r"\bdelivered\b", re.IGNORECASE),
    re.compile(r"\bshipment\b", re.IGNORECASE),
    re.compile(r"\bcourier\b", re.IGNORECASE),
    re.compile(r"\barrived\b", re.IGNORECASE),
    re.compile(r"\barrival\b", re.IGNORECASE),
    re.compile(r"\bpackaging\b", re.IGNORECASE),
    re.compile(r"\bpackage\b", re.IGNORECASE),
    # Roman Urdu and common misspellings
    re.compile(r"\b(?:delivry|dilivery|delivary|dlivery|dlvry|delevery)\b", re.IGNORECASE),
    re.compile(r"\bdeliver\b", re.IGNORECASE),
    re.compile(r"\bdelivers (?:hua|huwa|howa|hui|hue)\b", re.IGNORECASE),
    re.compile(r"\b(?:parcel|parsal|rider)\b", re.IGNORECASE),
    re.compile(r"\b(?:packing|packed|pin ?pack)\b", re.IGNORECASE),
    re.compile(r"\bpack (?:hua|huwa|howa|hone|ho)\b", re.IGNORECASE),
    re.compile(r"\b(?:pohnch|pohanch|pahunch|pahonch|pohonch|phunch|phnch)\w*", re.IGNORECASE),
    re.compile(r"\b(?:late|dair|der) (?:se|sy|say)\b", re.IGNORECASE),
    re.compile(r"\btime (?:pe|py|par|pr) (?:mil|pohan|pohn|aya|ayi|aaya|aagya|agya)\w*", re.IGNORECASE),
    re.compile(r"\bjaldi (?:mil|pohan|pohn|aya|ayi|aaya|aagya|agya)\w*", re.IGNORECASE),
)
DURABILITY_PATTERNS = (
    re.compile(r"\bdurable\b", re.IGNORECASE),
    re.compile(r"\bdurability\b", re.IGNORECASE),
    re.compile(r"\bbroke\b", re.IGNORECASE),
    re.compile(r"\bbroken\b", re.IGNORECASE),
    re.compile(r"\bstopped working\b", re.IGNORECASE),
    re.compile(r"\bdied\b", re.IGNORECASE),
    re.compile(r"\bfell apart\b", re.IGNORECASE),
    re.compile(r"\bwore out\b", re.IGNORECASE),
    re.compile(r"\bcracked\b", re.IGNORECASE),
    re.compile(r"\blasted\b", re.IGNORECASE),
    re.compile(r"\bstill works\b", re.IGNORECASE),
    re.compile(r"\bdid(?:n't| not) last\b", re.IGNORECASE),
    re.compile(
        r"\bafter (?:\d+|a|an|one|two|three|several) "
        r"(?:day|days|week|weeks|month|months|year|years)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bmonths later\b", re.IGNORECASE),
    # Roman Urdu and common misspellings
    re.compile(r"\b(?:toot|toota|tooti|toote|tootay|tootey)\b", re.IGNORECASE),
    re.compile(r"\btut (?:gaya|gya|gayi|gai|gyi)\b", re.IGNORECASE),
    re.compile(r"\b(?:kharab|khrab|kharaab|khraab) (?:ho|hu|hogaya|hogya|hogyi|hogai|hogayi)\w*", re.IGNORECASE),
    re.compile(r"\bband (?:ho|hogaya|hogya|hogyi|hogai|hogayi)\w*", re.IGNORECASE),
    re.compile(r"\bjal (?:gaya|gya|gayi|gai|gyi)\b", re.IGNORECASE),
    re.compile(r"\b(?:din|dino|dinon|hafte|hafta|haftay|hafty|mahina|mahine|mahinay|mahino|month|saal|sal) (?:(?:ke|k|kay|ky) )?(?:baad|bad)\b", re.IGNORECASE),
    re.compile(r"\b(?:chalna|chlna) band\b", re.IGNORECASE),
    re.compile(r"\b(?:abhi|ab|abi) (?:tak|tk) (?:\w+ ){0,2}?(?:chal|chl)\w*", re.IGNORECASE),
    re.compile(r"\b(?:kaam|kam) (?:karna|krna) (?:band|chor|chhor)\w*", re.IGNORECASE),
)
ASPECT_PATTERNS = {
    "quality": QUALITY_PATTERNS,
    "shipping": SHIPPING_PATTERNS,
    "durability": DURABILITY_PATTERNS,
}
CONTRASTS = r"but|lekin|lakin|laikin|lekn|lkn|likin|magar"
CLAUSE_SPLIT = re.compile(
    # Sentence ends (also "acha hai.Fast delivery" without a space), commas,
    # semicolons, and "but" in English or Roman Urdu.
    r"(?<=[.!?])\s+|(?<=[A-Za-z.]{2}[.!?])(?=[A-Za-z])|\s*;\s*|\s*,\s*"
    r"|\s+\b(?:" + CONTRASTS + r")\b\s+",
    re.IGNORECASE,
)
AND_SPLIT = re.compile(r"\s+\b(?:and|aur|or)\b\s+", re.IGNORECASE)
LEADING_CONJUNCTION = re.compile(r"^(?:and|aur|" + CONTRASTS + r")\s+", re.IGNORECASE)

CONFIDENCE_NOTE = (
    "confidence is the review model's probability of the "
    "predicted class, computed only on the clauses that mention the aspect. "
    "It is not a probability that the aspect was detected. A missing aspect "
    "has sentiment not_mentioned and confidence null."
)


def analyze_aspects(
    text: str,
    classify: Callable[[str], Mapping[str, object]],
) -> dict[str, dict[str, object]]:
    """Return quality, shipping, and durability sentiments for one review."""

    clauses = split_aspect_clauses(text)
    result: dict[str, dict[str, object]] = {}
    for aspect in ASPECTS:
        evidence = evidence_clauses(aspect, clauses)
        if not evidence:
            result[aspect] = {
                "sentiment": NOT_MENTIONED,
                "confidence": None,
                "evidence": [],
            }
            continue
        prediction = classify(" ".join(evidence))
        label = str(prediction["predicted_sentiment"])
        result[aspect] = {
            "sentiment": label,
            "confidence": float(prediction[f"{label}_probability"]),
            "evidence": evidence,
        }
    return result


def split_aspect_clauses(text: str) -> list[str]:
    """Split a review into clauses, then separate clauses that mix aspects."""

    if text is None or not str(text).strip():
        return []
    parts = [_clean_clause(part) for part in CLAUSE_SPLIT.split(str(text))]
    parts = [part for part in parts if part]
    clauses: list[str] = []
    for part in parts:
        if len(mentioned_aspects(part)) > 1 and AND_SPLIT.search(part):
            clauses.extend(
                _clean_clause(piece)
                for piece in AND_SPLIT.split(part)
                if _clean_clause(piece)
            )
        else:
            clauses.append(part)
    return clauses


def _clean_clause(text: str) -> str:
    cleaned = LEADING_CONJUNCTION.sub("", text.strip())
    return cleaned.strip(" ,")


def mentioned_aspects(clause: str) -> set[str]:
    """Return the target aspects explicitly mentioned in one clause."""

    return {
        aspect
        for aspect, patterns in ASPECT_PATTERNS.items()
        if any(pattern.search(clause) for pattern in patterns)
    }


def evidence_clauses(aspect: str, clauses: list[str]) -> list[str]:
    """Keep clauses for one aspect. A failure cue belongs to durability."""

    if aspect not in ASPECTS:
        raise ValueError(f"Unknown aspect: {aspect}.")
    selected: list[str] = []
    for clause in clauses:
        mentions = mentioned_aspects(clause)
        if aspect not in mentions:
            continue
        if aspect == "quality" and "durability" in mentions:
            continue
        selected.append(clause)
    return selected
