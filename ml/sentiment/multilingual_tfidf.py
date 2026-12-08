"""TF-IDF + logistic regression sentiment model for English and Roman Urdu.

Character n-grams tolerate Roman Urdu spelling variation. Word 1-2 grams add
what characters cannot see: negation that crosses a word boundary, as in
"acha nahi" ("not good"). Spelling normalization is part of the pipeline, so
training and serving always preprocess text the same way. Every vectorizer is
fitted on the training split only.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import joblib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from sentiment.text_normalization import normalize_roman_urdu

LABELS = ("negative", "neutral", "positive")
MODEL_NAME = "tfidf_logreg_multilingual"
MODEL_VERSION = "v2"


def normalize_for_model(text: str) -> str:
    return normalize_roman_urdu(text)


def redact_long_numbers(pipeline: Pipeline) -> int:
    """Remove phone-number-like text from a fitted vocabulary before it is shared.

    Reviews can contain phone numbers, and a vocabulary stores the words it saw.
    Each affected term is renamed to a placeholder that no text can produce; its
    column and weight stay, so predictions for other text do not change.
    Returns how many terms were renamed.
    """

    vectorizers = [vectorizer for _name, vectorizer in pipeline.named_steps["features"].transformer_list]
    numbers = {
        run
        for vectorizer in vectorizers
        if vectorizer.analyzer == "word"
        for term in vectorizer.vocabulary_
        for run in re.findall(r"\d{7,}", term)
    }
    renamed = 0
    for vectorizer in vectorizers:
        for term in list(vectorizer.vocabulary_):
            if vectorizer.analyzer == "word":
                private = re.search(r"\d{7,}", term) is not None
            else:  # character n-grams: pieces of one of those numbers
                digits = term.strip()
                private = len(digits) >= 4 and digits.isdigit() and any(digits in n for n in numbers)
            if private:
                vectorizer.vocabulary_[f"\x00redacted-{renamed}"] = vectorizer.vocabulary_.pop(term)
                renamed += 1
    return renamed


def build_pipeline(
    *,
    words: bool = True,
    normalize: bool = True,
    C: float = 2.0,
    class_weight: str | None = "balanced",
    seed: int = 42,
) -> Pipeline:
    preprocessor = normalize_for_model if normalize else None
    characters = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(2, 5),
        min_df=2,
        max_features=200_000,
        sublinear_tf=True,
        preprocessor=preprocessor,
        lowercase=not normalize,
    )
    features: list[tuple[str, TfidfVectorizer]] = [("characters", characters)]
    if words:
        features.append(
            (
                "words",
                TfidfVectorizer(
                    analyzer="word",
                    ngram_range=(1, 2),
                    min_df=2,
                    max_features=100_000,
                    sublinear_tf=True,
                    token_pattern=r"(?u)\b\w+\b",
                    preprocessor=preprocessor,
                    lowercase=not normalize,
                ),
            )
        )
    return Pipeline(
        [
            ("features", FeatureUnion(features)),
            ("classifier", LogisticRegression(C=C, max_iter=3000, class_weight=class_weight, random_state=seed)),
        ]
    )


class TfidfSentiment:
    """Probabilities in the fixed order negative, neutral, positive."""

    def __init__(self, pipeline: Pipeline) -> None:
        self.pipeline = pipeline

    def predict_proba(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, len(LABELS)))
        raw = self.pipeline.predict_proba(list(texts))
        classes = list(self.pipeline.classes_)
        out = np.zeros((len(texts), len(LABELS)))
        for position, label in enumerate(LABELS):
            if label in classes:
                out[:, position] = raw[:, classes.index(label)]
        return out

    def predict_labels(self, texts: list[str]) -> list[str]:
        return [LABELS[index] for index in self.predict_proba(texts).argmax(axis=1)]

    def save(self, directory: Path, extra: dict | None = None) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        redact_long_numbers(self.pipeline)
        joblib.dump(self.pipeline, directory / "model.joblib", compress=3)
        meta = {"model_name": MODEL_NAME, "model_version": MODEL_VERSION, "labels": list(LABELS), **(extra or {})}
        (directory / "model.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, directory: Path) -> "TfidfSentiment":
        # Only artifacts written by this project are loaded: joblib can run code.
        return cls(joblib.load(directory / "model.joblib"))
