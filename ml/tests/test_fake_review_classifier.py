"""Fake-review text classifier: data cleaning, threshold choice and inference rules."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from trust_verification import classifier, train


def test_clean_text_and_duplicate_key() -> None:
    assert train.clean_text("  Great PHONE \n works ") == "great phone works"
    assert train.clean_text(None) == ""
    assert train.duplicate_key("great phone, works!") == train.duplicate_key("great phone works")


def test_load_dataset_removes_duplicates_conflicts_and_short_texts(tmp_path) -> None:
    rows = [
        ("Books_5", 5.0, "CG", "Love this book, it reads so well."),
        ("Books_5", 5.0, "CG", "love this book it reads so well"),  # duplicate after cleaning
        ("Books_5", 4.0, "OR", "Shipping was slow but the print quality is fine."),
        ("Books_5", 4.0, "CG", "Same text with both labels here."),
        ("Books_5", 4.0, "OR", "same text with both labels here"),  # conflicting label
        ("Books_5", 1.0, "OR", "Bad"),  # too short
        ("Books_5", 3.0, "XX", "Unknown label should be dropped entirely."),
    ]
    path = tmp_path / "reviews.csv"
    pd.DataFrame(rows, columns=["category", "rating", "label", "text_"]).to_csv(path, index=False)

    frame, counts = train.load_dataset(path)

    assert counts["raw_rows"] == 7
    assert counts["conflicting_label_texts_removed"] == 2
    assert counts["duplicate_texts_removed"] == 1
    assert counts["final_rows"] == 2
    assert sorted(frame["y"].tolist()) == [0, 1]


def test_threshold_is_chosen_from_validation_f1() -> None:
    truth = np.array([0, 0, 0, 1, 1, 1])
    probabilities = np.array([0.1, 0.2, 0.62, 0.65, 0.8, 0.9])
    threshold = train.choose_threshold(truth, probabilities)
    assert 0.62 < threshold <= 0.65


def test_evaluate_reports_confusion_matrix() -> None:
    metrics = train.evaluate(np.array([0, 1, 1, 0]), np.array([0.2, 0.9, 0.3, 0.7]), 0.5)
    assert metrics["confusion_matrix"] == {"true_negative": 1, "false_positive": 1, "false_negative": 1, "true_positive": 1}
    assert metrics["precision"] == metrics["recall"] == 0.5


def test_missing_model_returns_none(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(classifier, "MODEL_PATH", tmp_path / "missing.joblib")
    monkeypatch.setattr(classifier, "CONFIG_PATH", tmp_path / "missing.json")
    assert classifier.text_fake_probabilities(["any text at all here"]) is None
    assert classifier.model_info() is None


def test_short_texts_are_not_scored(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    import joblib

    texts = [f"generated sounding review number {index} with many words here" for index in range(20)]
    texts += [f"real customer wrote about delivery problem {index} and the charger" for index in range(20)]
    pipeline = train.build_pipeline()
    pipeline.set_params(features__words__min_df=1, features__chars__min_df=1)
    pipeline.fit(texts, [1] * 20 + [0] * 20)
    model_path, config_path = tmp_path / "model.joblib", tmp_path / "config.json"
    joblib.dump(pipeline, model_path)
    config_path.write_text(json.dumps({"model_version": "test", "threshold": 0.5, "min_words": 5}), encoding="utf-8")
    monkeypatch.setattr(classifier, "MODEL_PATH", model_path)
    monkeypatch.setattr(classifier, "CONFIG_PATH", config_path)

    scores = classifier.text_fake_probabilities(["very good", None, "generated sounding review number 3 with many words here"])

    assert scores[0] is None and scores[1] is None
    assert 0.0 <= scores[2] <= 1.0
    assert classifier.model_info() == {"model_version": "test", "threshold": 0.5, "min_words": 5}


def test_shipped_model_files_agree() -> None:
    if not (train.MODEL_PATH.is_file() and train.CONFIG_PATH.is_file()):
        pytest.skip("model not trained in this checkout")
    config = json.loads(train.CONFIG_PATH.read_text(encoding="utf-8"))
    evaluation = json.loads(train.METRICS_PATH.read_text(encoding="utf-8"))
    assert config["model_version"] == evaluation["model_version"] == train.MODEL_VERSION
    assert config["threshold"] == evaluation["test"]["threshold"]
    assert evaluation["test"]["f1"] > 0.85
