"""Aspect sentiment for quality, shipping, and durability.

The Amazon cell-phone file has no aspect labels. This module does not train
an aspect model and does not report supervised aspect accuracy.

A clause is kept for an aspect only when its wording mentions that aspect.
The fine-tuned overall review model then classifies that clause. A review can
therefore carry different sentiments for different aspects. An aspect with no
mention is ``not_mentioned`` and its confidence is null.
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
)
DURABILITY_PATTERNS = (
    re.compile(r"\bdurable\b", re.IGNORECASE),
    re.compile(r"\bdurability\b", re.IGNORECASE),
    re.compile(r"\bbroke\b", re.IGNORECASE),
    re.compile(r"\bbroken\b", re.IGNORECASE),
    re.compile(r"\bstopped working\b", re.IGNORECASE),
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
)
ASPECT_PATTERNS = {
    "quality": QUALITY_PATTERNS,
    "shipping": SHIPPING_PATTERNS,
    "durability": DURABILITY_PATTERNS,
}
CLAUSE_SPLIT = re.compile(
    r"(?<=[.!?])\s+|\s*;\s*|\s*,\s*|\s+\bbut\b\s+",
    re.IGNORECASE,
)
AND_SPLIT = re.compile(r"\s+\band\b\s+", re.IGNORECASE)
LEADING_CONJUNCTION = re.compile(r"^(?:but|and)\s+", re.IGNORECASE)

CONFIDENCE_NOTE = (
    "confidence is the fine-tuned review model's softmax probability of the "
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
