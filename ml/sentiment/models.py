"""Load the review models the application uses.

Sentiment comes from the candidate that measured best on held-out reviews (see
``sentiment.classifier``), with the older English BERT checkpoint as the last
fallback. The abstractive summary uses the pretrained DistilBART CNN model and
only for English text. Nothing here trains a model, and PyTorch is imported only
when a model needs it, so the API runs without it.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[1]
LOCAL_DEPS = ML_ROOT.parent / ".pydeps"
if LOCAL_DEPS.exists() and str(LOCAL_DEPS) not in sys.path:
    sys.path.insert(0, str(LOCAL_DEPS))

from sentiment.classifier import BERT_DIR, load_classifier
from sentiment.language import detect_language
from sentiment.service import ReviewNlpError, analyze_reviews
from sentiment.summarize import MODEL_NAME, generate_summary, load_summarizer
from shared.model_cache import cached, file_stamp
from shared.device import select_device, to_device

logger = logging.getLogger(__name__)

SENTIMENT_DIR = BERT_DIR
BERT_MAX_LENGTH = 128
SUMMARIZER_FREE_BYTES = 1_800_000_000
DOWNLOAD_ENV = "VEXTRO_DOWNLOAD_MODELS"
_SUMMARIZER: tuple[Callable[[str], str], dict[str, object]] | None = None


class SummarizerUnavailable(RuntimeError):
    """The abstractive summarizer cannot be loaded on this machine."""


def analyze_with_saved_models(
    product_id: int,
    reviews: Sequence[str],
) -> dict[str, object]:
    """Analyze one request with the selected sentiment model and DistilBART."""

    predict, sentiment_meta = load_classifier()
    summarizer_box: dict[str, object] = {"name": MODEL_NAME}

    def abstractive(text: str) -> str:
        # DistilBART was trained on English news, so Roman Urdu input would
        # produce text the reviews do not say.
        if detect_language(text) != "en":
            summarizer_box.update(
                {"used": False, "reason": "These reviews are not mainly English, so the summary quotes them."}
            )
            return ""
        try:
            generator, meta = _summarizer()
        except SummarizerUnavailable as error:
            summarizer_box.update({"used": False, "available": False, "reason": str(error)})
            return ""
        summarizer_box.update({**meta, "used": True})
        return generator(text)

    result = analyze_reviews(
        product_id,
        reviews,
        predict_batch=predict,
        abstractive=abstractive,
    )
    result["models"] = {
        "sentiment": sentiment_meta,
        "summarizer": summarizer_box,
    }
    result["limitations"] = [*result["limitations"], *_model_limitations(sentiment_meta, summarizer_box)]
    return result


def _model_limitations(sentiment: dict[str, object], summarizer: dict[str, object]) -> list[str]:
    notes = ["Urdu-script reviews were not part of the sentiment evaluation."]
    if sentiment.get("name") == "bert_english":
        notes.append("The serving model was trained on English only, so Roman Urdu reviews may be misread.")
    if sentiment.get("name") in ("ensemble", "xlmr", "bert_english"):
        notes.append("The neural model reads only the start of a very long review.")
    if summarizer.get("used") is False and summarizer.get("reason"):
        notes.append(str(summarizer["reason"]))
    return notes


def predict_texts(
    texts: Sequence[str],
    model,
    tokenizer,
    device,
    batch_size: int = 16,
    max_length: int = BERT_MAX_LENGTH,
) -> list[dict[str, float | str]]:
    """Classify texts with the English BERT checkpoint in fixed batches."""

    if not texts:
        return []
    import torch

    from sentiment.bert_sentiment import probabilities_from_logits

    model.eval()
    predictions: list[dict[str, float | str]] = []
    for start in range(0, len(texts), batch_size):
        chunk = [str(text) for text in texts[start : start + batch_size]]
        encoded = tokenizer(
            chunk,
            padding=True,
            truncation=True,
            max_length=max_length,
            return_tensors="pt",
        )
        inputs = {
            "input_ids": encoded["input_ids"].to(device),
            "attention_mask": encoded["attention_mask"].to(device),
        }
        with torch.inference_mode():
            logits = model(**inputs).logits.detach().cpu()
        predictions.extend(probabilities_from_logits(row) for row in logits)
    return predictions


def _sentiment_predictor() -> tuple[
    Callable[[Sequence[str]], list[dict[str, float | str]]],
    dict[str, object],
]:
    """The English BERT checkpoint."""

    stamp = file_stamp(SENTIMENT_DIR / "config.json")
    weights = file_stamp(SENTIMENT_DIR / "model.safetensors")
    if stamp is None or weights is None:
        raise ReviewNlpError(f"Fine-tuned sentiment model was not found at {SENTIMENT_DIR}.")
    loaded = cached(("sentiment", stamp, weights), _load_sentiment_predictor)
    if not isinstance(loaded, tuple) or len(loaded) != 2:
        raise ReviewNlpError("The saved sentiment model could not be read.")
    predict, meta = loaded
    return predict, dict(meta)


def _load_sentiment_predictor() -> tuple[
    Callable[[Sequence[str]], list[dict[str, float | str]]],
    dict[str, object],
]:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(SENTIMENT_DIR)
    model = AutoModelForSequenceClassification.from_pretrained(SENTIMENT_DIR)
    model, device = to_device(model, select_device())
    model.eval()
    parameters = sum(parameter.numel() for parameter in model.parameters())

    def predict(texts: Sequence[str]) -> list[dict[str, float | str]]:
        return predict_texts(texts, model, tokenizer, device)

    meta = {
        "name": "bert-base-uncased",
        "checkpoint": "artifacts/sentiment_bert/fine_tuned",
        "fine_tuned": True,
        "device": device.type,
        "parameters": parameters,
        "max_length": BERT_MAX_LENGTH,
    }
    return predict, meta


def _summarizer() -> tuple[Callable[[str], str], dict[str, object]]:
    """DistilBART from the local cache.

    A request never starts a large download unless ``VEXTRO_DOWNLOAD_MODELS``
    is set. Until the weights are present the extractive summary is shown.
    """

    global _SUMMARIZER
    if _SUMMARIZER is not None:
        return _SUMMARIZER
    allow_download = os.environ.get(DOWNLOAD_ENV, "").strip().lower() in {"1", "true", "yes"}
    try:
        import torch

        device = select_device()
        if device.type == "cuda" and _free_gpu_bytes() < SUMMARIZER_FREE_BYTES:
            device = torch.device("cpu")
        tokenizer, model, selected, parameters = load_summarizer(
            device=device, local_files_only=not allow_download
        )
    except Exception as error:  # missing packages or weights
        logger.warning("The abstractive summarizer could not be loaded: %s", error)
        raise SummarizerUnavailable(
            "The DistilBART summarizer is not installed on this machine, so the summary quotes the reviews."
        ) from error

    def generate(text: str) -> str:
        summary, _meta = generate_summary(text, tokenizer, model, selected)
        return summary

    _SUMMARIZER = (
        generate,
        {
            "name": MODEL_NAME,
            "fine_tuned": False,
            "device": selected.type,
            "parameters": parameters,
        },
    )
    return _SUMMARIZER


def _free_gpu_bytes() -> int:
    import torch

    if not torch.cuda.is_available():
        return 0
    free, _total = torch.cuda.mem_get_info()
    return int(free)
