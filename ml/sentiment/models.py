"""Load the saved sentiment model and the pretrained summarizer.

The sentiment checkpoint is the fine-tuned bert-base-uncased classifier.
The summarizer is the pretrained DistilBART CNN model. Neither call trains
a model. The summarizer stays on CPU when the GPU does not have room for it
beside the sentiment model.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[1]
LOCAL_DEPS = ML_ROOT.parent / ".pydeps"
if LOCAL_DEPS.exists() and str(LOCAL_DEPS) not in sys.path:
    sys.path.insert(0, str(LOCAL_DEPS))

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from sentiment.bert_sentiment import (
    ARTIFACT_DIR,
    MAX_LENGTH,
    probabilities_from_logits,
)
from sentiment.service import ReviewNlpError, analyze_reviews
from sentiment.summarize import MODEL_NAME, generate_summary, load_summarizer
from shared.model_cache import cached, file_stamp

SENTIMENT_DIR = ARTIFACT_DIR / "fine_tuned"
SUMMARIZER_FREE_BYTES = 1_800_000_000
_SUMMARIZER: tuple[Callable[[str], str], dict[str, object]] | None = None


def analyze_with_saved_models(
    product_id: int,
    reviews: Sequence[str],
) -> dict[str, object]:
    """Analyze one request with the saved sentiment model and DistilBART."""

    predict, sentiment_meta = _sentiment_predictor()
    summarizer_box: dict[str, object] = {}

    def abstractive(text: str) -> str:
        generator, meta = _summarizer()
        summarizer_box.update(meta)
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
    return result


def predict_texts(
    texts: Sequence[str],
    model: torch.nn.Module,
    tokenizer: AutoTokenizer,
    device: torch.device,
    batch_size: int = 16,
    max_length: int = MAX_LENGTH,
) -> list[dict[str, float | str]]:
    """Classify texts in fixed batches. Empty input returns an empty list."""

    if not texts:
        return []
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
    tokenizer = AutoTokenizer.from_pretrained(SENTIMENT_DIR)
    model = AutoModelForSequenceClassification.from_pretrained(SENTIMENT_DIR)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    model.eval()
    parameters = sum(parameter.numel() for parameter in model.parameters())

    def predict(texts: Sequence[str]) -> list[dict[str, float | str]]:
        return predict_texts(texts, model, tokenizer, device)

    meta = {
        "name": "bert-base-uncased",
        "checkpoint": str(SENTIMENT_DIR),
        "fine_tuned": True,
        "device": device.type,
        "parameters": parameters,
        "max_length": MAX_LENGTH,
    }
    return predict, meta


def _summarizer() -> tuple[Callable[[str], str], dict[str, object]]:
    global _SUMMARIZER
    if _SUMMARIZER is not None:
        return _SUMMARIZER
    if torch.cuda.is_available() and _free_gpu_bytes() < SUMMARIZER_FREE_BYTES:
        device = torch.device("cpu")
    else:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer, model, selected, parameters = load_summarizer(device=device)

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
    if not torch.cuda.is_available():
        return 0
    free, _total = torch.cuda.mem_get_info()
    return int(free)
