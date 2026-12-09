"""XLM-RoBERTa (a multilingual BERT-family model) for review sentiment.

The base checkpoint is ``cardiffnlp/twitter-xlm-roberta-base-sentiment``.
Weights are read from the safetensors revision, so loading never unpickles
code. PyTorch and transformers are imported only when a model is used.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from shared.device import select_device, to_device

BASE_MODEL = "cardiffnlp/twitter-xlm-roberta-base-sentiment"
BASE_WEIGHTS_REVISION = "refs/pr/15"  # the official repository only ships a pickle file
LABELS = ("negative", "neutral", "positive")  # order of the cardiffnlp head
MAX_LENGTH = 160


class XLMRSentiment:
    """A local fine-tuned directory, or the published base model."""

    def __init__(
        self,
        source: str | Path = BASE_MODEL,
        *,
        local_files_only: bool = True,
        device: str | None = None,
    ) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        self.source = str(source)
        is_base = self.source == BASE_MODEL
        self.tokenizer = AutoTokenizer.from_pretrained(self.source, local_files_only=local_files_only)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            self.source,
            revision=BASE_WEIGHTS_REVISION if is_base else None,
            use_safetensors=True,
            local_files_only=local_files_only,
        )
        self.model, self.device = to_device(self.model, select_device(device))
        self.model.eval()

    def predict_proba(self, texts: list[str], *, batch_size: int = 32) -> np.ndarray:
        """Class probabilities in the order negative, neutral, positive."""

        if not texts:
            return np.zeros((0, len(LABELS)))
        cleaned = [text if text and text.strip() else "." for text in texts]
        # Batches of similar length waste far less time on padding.
        order = sorted(range(len(cleaned)), key=lambda index: len(cleaned[index]))
        output = np.zeros((len(cleaned), len(LABELS)))
        with self.torch.inference_mode():
            for start in range(0, len(order), batch_size):
                chosen = order[start : start + batch_size]
                encoded = self.tokenizer(
                    [cleaned[index] for index in chosen],
                    padding=True,
                    truncation=True,
                    max_length=MAX_LENGTH,
                    return_tensors="pt",
                ).to(self.device)
                logits = self.model(**encoded).logits.float()
                probabilities = self.torch.softmax(logits, dim=-1).cpu().numpy()
                output[chosen] = probabilities
        return output
