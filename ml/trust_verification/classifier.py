"""Load the trained fake-review text classifier and score review texts.

The backend calls ``text_fake_probabilities``. When the model file is missing
(for example on a fresh clone before training) it returns ``None`` and the
review-risk engine keeps working with its rule signals only.
"""

from __future__ import annotations

import json
from pathlib import Path

from shared.model_cache import cached, file_stamp
from trust_verification.train import CONFIG_PATH, MODEL_PATH, clean_text


def _load() -> tuple[object, dict[str, object]] | None:
    model_stamp, config_stamp = file_stamp(MODEL_PATH), file_stamp(CONFIG_PATH)
    if model_stamp is None or config_stamp is None:
        return None

    def loader() -> tuple[object, dict[str, object]]:
        import joblib

        return joblib.load(MODEL_PATH), json.loads(Path(CONFIG_PATH).read_text(encoding="utf-8"))

    return cached(("fake_review_classifier", model_stamp, config_stamp), loader)  # type: ignore[return-value]


def model_info() -> dict[str, object] | None:
    """Version and threshold of the loaded model, or None when unavailable."""

    loaded = _load()
    if loaded is None:
        return None
    _, config = loaded
    return {"model_version": config["model_version"], "threshold": config["threshold"], "min_words": config["min_words"]}


def text_fake_probabilities(texts: list[str | None]) -> list[float | None] | None:
    """Probability that each text is computer-generated or templated.

    Returns None when the model is unavailable. Texts shorter than the
    model's ``min_words`` (from its training data) get None, because the
    model saw almost no texts that short.
    """

    loaded = _load()
    if loaded is None:
        return None
    model, config = loaded
    min_words = int(config["min_words"])
    cleaned = [clean_text(text) for text in texts]
    usable = [index for index, text in enumerate(cleaned) if len(text.split()) >= min_words]
    result: list[float | None] = [None] * len(texts)
    if usable:
        probabilities = model.predict_proba([cleaned[index] for index in usable])[:, 1]
        for index, probability in zip(usable, probabilities):
            result[index] = round(float(probability), 4)
    return result
