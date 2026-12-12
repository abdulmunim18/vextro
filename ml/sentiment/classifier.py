"""The sentiment model the application serves, with a fallback order.

``sentiment.evaluate_multilingual`` scores every candidate on held-out reviews
and writes ``selection.json``. The first candidate in that order whose files are
present is loaded. The XLM-R weights are stored with Git LFS: a clone that has
not run ``git lfs pull``, or a machine without PyTorch, serves the TF-IDF model,
and the response says so.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

from sentiment.service import ReviewNlpError
from sentiment.text_normalization import clean_text
from shared.model_cache import cached, file_stamp

logger = logging.getLogger(__name__)

ML_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_DIR = ML_ROOT / "artifacts" / "sentiment_multilingual"
TFIDF_DIR = ARTIFACT_DIR / "tfidf"
XLMR_DIR = ARTIFACT_DIR / "xlmr"
BERT_DIR = ML_ROOT / "artifacts" / "sentiment_bert" / "fine_tuned"
SELECTION_PATH = ARTIFACT_DIR / "selection.json"

LABELS = ("negative", "neutral", "positive")
DEFAULT_ORDER = ("tfidf", "bert_english")
DISPLAY_NAMES = {
    "ensemble": "XLM-RoBERTa and TF-IDF ensemble (multilingual BERT)",
    "xlmr": "XLM-RoBERTa (multilingual BERT)",
    "tfidf": "TF-IDF character and word n-grams",
    "bert_english": "BERT (English only)",
}
LANGUAGES = {
    "ensemble": ["en", "roman_ur"],
    "xlmr": ["en", "roman_ur"],
    "tfidf": ["en", "roman_ur"],
    "bert_english": ["en"],
}

Predict = Callable[[Sequence[str]], list[dict[str, float | str]]]


def load_selection() -> dict[str, object]:
    """The measured candidate order, or an empty mapping before any evaluation."""

    if not SELECTION_PATH.is_file():
        return {}
    try:
        loaded = json.loads(SELECTION_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("Ignoring an unreadable %s", SELECTION_PATH.name)
        return {}
    return loaded if isinstance(loaded, dict) else {}


def candidate_order(selection: dict[str, object]) -> list[str]:
    order = [name for name in selection.get("order") or [] if name in DISPLAY_NAMES]
    order.extend(name for name in DEFAULT_ORDER if name not in order)
    return order


def required_files(name: str) -> tuple[Path, ...]:
    xlmr = (XLMR_DIR / "config.json", XLMR_DIR / "model.safetensors")
    tfidf = (TFIDF_DIR / "model.joblib",)
    return {
        "ensemble": xlmr + tfidf,
        "xlmr": xlmr,
        "tfidf": tfidf,
        "bert_english": (BERT_DIR / "config.json", BERT_DIR / "model.safetensors"),
    }[name]


def is_lfs_pointer(path: Path) -> bool:
    """True for the small text file Git leaves when LFS content was not fetched."""

    if path.stat().st_size > 1024:
        return False
    with path.open("rb") as handle:
        return handle.read(64).startswith(b"version https://git-lfs")


def fingerprint() -> tuple[object, ...]:
    """Changes whenever an artifact or the selection file changes."""

    paths = (
        SELECTION_PATH,
        TFIDF_DIR / "model.joblib",
        XLMR_DIR / "model.safetensors",
        BERT_DIR / "model.safetensors",
    )
    return tuple(file_stamp(path) for path in paths)


def load_classifier() -> tuple[Predict, dict[str, object]]:
    """Return the predictor the application uses and a description of it."""

    predict, meta = cached(("sentiment_classifier", fingerprint()), _load_first_available)
    return predict, dict(meta)


def as_predictions(probabilities: np.ndarray) -> list[dict[str, float | str]]:
    """Probabilities in the order negative, neutral, positive to the service shape."""

    rows = []
    for row in probabilities:
        rows.append(
            {
                "predicted_sentiment": LABELS[int(np.argmax(row))],
                "negative_probability": float(row[0]),
                "neutral_probability": float(row[1]),
                "positive_probability": float(row[2]),
            }
        )
    return rows


def _load_first_available() -> tuple[Predict, dict[str, object]]:
    selection = load_selection()
    skipped: dict[str, str] = {}
    for name in candidate_order(selection):
        if name == "ensemble" and selection.get("ensemble_xlmr_weight") is None:
            skipped[name] = "no ensemble weight has been measured"
            continue
        if not all(path.is_file() for path in required_files(name)):
            skipped[name] = "model files not found"
            continue
        if any(is_lfs_pointer(path) for path in required_files(name)):
            logger.warning("Sentiment candidate %s needs its weights: run `git lfs pull`.", name)
            skipped[name] = "weights not downloaded (run git lfs pull)"
            continue
        try:
            predict = _build(name, selection)
        except Exception:  # a broken artifact must not take the page down
            logger.warning("Sentiment candidate %s could not be loaded", name, exc_info=True)
            skipped[name] = "model could not be loaded"
            continue
        return predict, _describe(name, selection, skipped)
    raise ReviewNlpError(
        "A sentiment model was not found under ml/artifacts. "
        "Train one with sentiment.train_multilingual or restore the saved BERT model."
    )


def _build(name: str, selection: dict[str, object]) -> Predict:
    if name == "bert_english":
        from sentiment import models

        predict, _meta = models._sentiment_predictor()
        return predict

    if name in ("tfidf", "ensemble"):
        from sentiment.multilingual_tfidf import TfidfSentiment

        tfidf = TfidfSentiment.load(TFIDF_DIR)
    if name in ("xlmr", "ensemble"):
        from sentiment.xlmr import XLMRSentiment

        xlmr = XLMRSentiment(XLMR_DIR)

    if name == "tfidf":
        probabilities = tfidf.predict_proba
    elif name == "xlmr":
        probabilities = xlmr.predict_proba
    else:
        weight = float(selection["ensemble_xlmr_weight"])

        def probabilities(texts: list[str]) -> np.ndarray:
            return weight * xlmr.predict_proba(texts) + (1 - weight) * tfidf.predict_proba(texts)

    def predict(texts: Sequence[str]) -> list[dict[str, float | str]]:
        # The same cleaning the training data went through.
        cleaned = [clean_text(text) or str(text) for text in texts]
        return as_predictions(probabilities(cleaned)) if cleaned else []

    return predict


def _describe(name: str, selection: dict[str, object], skipped: dict[str, str]) -> dict[str, object]:
    def measured(key: str) -> object:
        values = selection.get(key)
        return values.get(name) if isinstance(values, dict) else None

    meta: dict[str, object] = {
        "name": name,
        "label": DISPLAY_NAMES[name],
        "languages": LANGUAGES[name],
        "validation_macro_f1": measured("validation_macro_f1"),
        "test_macro_f1": measured("test_macro_f1"),
        "skipped": skipped,
    }
    if name == "ensemble":
        meta["xlmr_weight"] = float(selection["ensemble_xlmr_weight"])
    return meta
