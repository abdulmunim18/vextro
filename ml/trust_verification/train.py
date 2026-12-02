"""Train and evaluate the fake-review text classifier (Module 6.10).

Run from the ml/ folder:

    python -m trust_verification.train

Data: "Fake Reviews Dataset" by Joni Salminen et al. (OSF project tyue9,
CC BY 4.0), 20k human-written (OR) and 20k computer-generated (CG) product
reviews. Saved as ml/datasets/fake_reviews/fake_reviews_dataset.csv.

What the model learns: whether review text reads like generated or templated
text rather than an ordinary customer review. It does not prove that a review
is fake, and it knows nothing about who wrote the review. Behaviour signals
(duplicates, bursts, reviewer history) stay in the backend review-risk engine.

Method:
1. Clean the text and remove duplicate texts before splitting, so the same
   text can never be in both training and test data.
2. Split 70 / 15 / 15 (train / validation / test), stratified by label and
   product category, with a fixed seed.
3. TF-IDF on words (1-2 grams) and characters (3-5 grams), then logistic
   regression. Probabilities are calibrated with sigmoid calibration.
4. The decision threshold is chosen on the validation set only. The test set
   is used once, for the final numbers.
"""

from __future__ import annotations

import hashlib
import json
import platform
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.calibration import CalibratedClassifierCV
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline

ML_ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = ML_ROOT / "datasets" / "fake_reviews" / "fake_reviews_dataset.csv"
ARTIFACT_DIR = ML_ROOT / "artifacts" / "fake_review_classifier"
MODEL_PATH = ARTIFACT_DIR / "model.joblib"
METRICS_PATH = ARTIFACT_DIR / "evaluation.json"
CONFIG_PATH = ARTIFACT_DIR / "model_config.json"

MODEL_VERSION = "fake-review-text-v1"
SEED = 42
MIN_WORDS = 3
DATASET_SOURCE = {
    "name": "Fake Reviews Dataset",
    "authors": "Joni Salminen, Chandrashekhar Kandpal, Ahmed Mohamed Kamel, Soon-gyo Jung, Bernard J. Jansen",
    "paper": "Creating and detecting fake reviews of online products. Journal of Retailing and Consumer Services 64 (2022) 102771",
    "url": "https://osf.io/tyue9/",
    "license": "CC BY 4.0",
    "labels": {"CG": "computer-generated (fake)", "OR": "original human review"},
}


def clean_text(value: object) -> str:
    """Unicode, case and whitespace normalisation used for training and inference."""

    text = unicodedata.normalize("NFKC", str(value or ""))
    return " ".join(text.casefold().split())


def duplicate_key(text: str) -> str:
    """Key that treats texts differing only in punctuation or spacing as the same."""

    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_dataset(path: Path = DATASET_PATH) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return clean, de-duplicated rows with a binary label (1 = computer-generated)."""

    raw = pd.read_csv(path)
    raw = raw.rename(columns={"text_": "text"})
    counts = {"raw_rows": int(len(raw))}

    frame = raw[raw["label"].isin(["CG", "OR"])].copy()
    frame["text"] = frame["text"].map(clean_text)
    frame = frame[frame["text"].str.split().str.len() >= MIN_WORDS]
    counts["after_label_and_length_filter"] = int(len(frame))

    frame["key"] = frame["text"].map(duplicate_key)
    # A text that appears with both labels cannot teach anything; drop it.
    label_sets = frame.groupby("key")["label"].nunique()
    conflicting = set(label_sets[label_sets > 1].index)
    counts["conflicting_label_texts_removed"] = int(frame["key"].isin(conflicting).sum())
    frame = frame[~frame["key"].isin(conflicting)]
    before = len(frame)
    frame = frame.drop_duplicates("key")
    counts["duplicate_texts_removed"] = int(before - len(frame))

    frame["y"] = (frame["label"] == "CG").astype(int)
    frame = frame.reset_index(drop=True)
    counts["final_rows"] = int(len(frame))
    counts["computer_generated"] = int(frame["y"].sum())
    counts["original"] = int((frame["y"] == 0).sum())
    return frame[["category", "rating", "text", "y"]], counts


def build_pipeline() -> Pipeline:
    features = FeatureUnion(
        [
            (
                "words",
                TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=60000, sublinear_tf=True),
            ),
            (
                "chars",
                TfidfVectorizer(
                    analyzer="char_wb", ngram_range=(3, 5), min_df=3, max_features=60000, sublinear_tf=True
                ),
            ),
        ]
    )
    classifier = CalibratedClassifierCV(
        LogisticRegression(C=4.0, max_iter=2000, solver="liblinear"),
        method="sigmoid",
        cv=3,
    )
    return Pipeline([("features", features), ("classifier", classifier)])


def choose_threshold(y_true: np.ndarray, probabilities: np.ndarray) -> float:
    """Threshold with the best F1 on validation data (ties go to the higher threshold)."""

    best_threshold, best_f1 = 0.5, -1.0
    for threshold in np.round(np.arange(0.30, 0.91, 0.01), 2):
        score = f1_score(y_true, probabilities >= threshold, zero_division=0)
        if score > best_f1 or (score == best_f1 and threshold > best_threshold):
            best_threshold, best_f1 = float(threshold), float(score)
    return best_threshold


def calibration_table(y_true: np.ndarray, probabilities: np.ndarray, bins: int = 10) -> list[dict[str, float]]:
    edges = np.linspace(0, 1, bins + 1)
    table = []
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (probabilities >= low) & ((probabilities < high) if high < 1 else (probabilities <= high))
        if mask.sum():
            table.append(
                {
                    "bin": f"{low:.1f}-{high:.1f}",
                    "reviews": int(mask.sum()),
                    "mean_predicted": round(float(probabilities[mask].mean()), 4),
                    "actual_fake_rate": round(float(y_true[mask].mean()), 4),
                }
            )
    return table


def evaluate(y_true: np.ndarray, probabilities: np.ndarray, threshold: float) -> dict[str, object]:
    predicted = (probabilities >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, predicted, labels=[0, 1]).ravel()
    return {
        "reviews": int(len(y_true)),
        "threshold": threshold,
        "accuracy": round(float(accuracy_score(y_true, predicted)), 4),
        "precision": round(float(precision_score(y_true, predicted, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, predicted, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, predicted, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, probabilities)), 4),
        "brier_score": round(float(brier_score_loss(y_true, probabilities)), 4),
        "confusion_matrix": {"true_negative": int(tn), "false_positive": int(fp), "false_negative": int(fn), "true_positive": int(tp)},
        "calibration": calibration_table(y_true, probabilities),
    }


def main() -> None:
    frame, counts = load_dataset()
    strata = frame["y"].astype(str) + "|" + frame["category"].astype(str)
    train, rest = train_test_split(frame, test_size=0.30, random_state=SEED, stratify=strata)
    rest_strata = rest["y"].astype(str) + "|" + rest["category"].astype(str)
    validation, test = train_test_split(rest, test_size=0.50, random_state=SEED, stratify=rest_strata)

    pipeline = build_pipeline()
    pipeline.fit(train["text"], train["y"])

    validation_probabilities = pipeline.predict_proba(validation["text"])[:, 1]
    threshold = choose_threshold(validation["y"].to_numpy(), validation_probabilities)
    test_probabilities = pipeline.predict_proba(test["text"])[:, 1]

    baseline = DummyClassifier(strategy="most_frequent").fit(train["text"], train["y"])
    baseline_predicted = baseline.predict(test["text"])

    test_metrics = evaluate(test["y"].to_numpy(), test_probabilities, threshold)
    per_category = {}
    for category, rows in test.groupby("category"):
        mask = test["category"] == category
        per_category[str(category)] = {
            "reviews": int(mask.sum()),
            "f1": round(float(f1_score(rows["y"], test_probabilities[mask.to_numpy()] >= threshold, zero_division=0)), 4),
        }

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, MODEL_PATH, compress=3)

    evaluation = {
        "model_version": MODEL_VERSION,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset_counts": counts,
        "split": {"train": int(len(train)), "validation": int(len(validation)), "test": int(len(test)), "seed": SEED},
        "validation": evaluate(validation["y"].to_numpy(), validation_probabilities, threshold),
        "test": test_metrics,
        "test_by_category": per_category,
        "baseline_most_frequent_test_accuracy": round(float(accuracy_score(test["y"], baseline_predicted)), 4),
    }
    METRICS_PATH.write_text(json.dumps(evaluation, indent=2), encoding="utf-8")

    # The model only scores texts as long as the ones it learned from. Almost
    # no training review is under this length, so shorter texts would be
    # outside what the model has seen and its probability would mean little.
    inference_min_words = int(np.percentile(train["text"].str.split().str.len(), 5))
    config = {
        "model_version": MODEL_VERSION,
        "threshold": threshold,
        "positive_label": "computer-generated / templated text",
        "min_words": inference_min_words,
        "min_words_reason": "5th percentile of training review length; shorter reviews are not scored by the model",
        "dataset": {**DATASET_SOURCE, "sha256": file_sha256(DATASET_PATH)},
        "features": "TF-IDF words 1-2 grams (60k) + characters 3-5 grams (60k), sublinear tf",
        "classifier": "Logistic regression (C=4, liblinear), sigmoid-calibrated, 3-fold",
        "python": platform.python_version(),
        "scikit_learn": sklearn.__version__,
    }
    CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding="utf-8")

    print(json.dumps({"counts": counts, "threshold": threshold, "inference_min_words": inference_min_words, "test": {k: v for k, v in test_metrics.items() if k != "calibration"}}, indent=2))
    print(f"Model: {MODEL_PATH} ({MODEL_PATH.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
