"""Tests for label encoding and softmax output. They do not load BERT."""

from __future__ import annotations

import torch
import pytest

from sentiment.bert_sentiment import (
    LABEL_NAMES,
    class_weights_from_labels,
    encode_labels,
    probabilities_from_logits,
)


def test_label_encoding_matches_the_saved_order() -> None:
    assert encode_labels(["negative", "neutral", "positive"]) == [0, 1, 2]
    with pytest.raises(ValueError):
        encode_labels(["mixed"])


def test_frequent_class_receives_the_smaller_weight() -> None:
    weights = class_weights_from_labels([2, 2, 2, 2, 0, 1], 3)

    assert weights[0] == weights[1]
    assert float(weights[0]) > float(weights[2])


def test_softmax_probabilities_sum_to_one_and_name_the_three_classes() -> None:
    result = probabilities_from_logits(torch.tensor([0.0, 0.0, 0.0]))

    total = (
        result["negative_probability"]
        + result["neutral_probability"]
        + result["positive_probability"]
    )
    assert total == pytest.approx(1.0)
    assert result["negative_probability"] == pytest.approx(1 / 3)
    assert result["predicted_sentiment"] in LABEL_NAMES
