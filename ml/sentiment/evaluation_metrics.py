"""Classification metrics shared by every sentiment model comparison."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)

LABELS = ("negative", "neutral", "positive")
NEGATION = re.compile(r"\b(?:not|no|never|nothing|dont|don't|didn't|didnt|isn't|nahi|nahin|nhi|nai|na|mat)\b", re.IGNORECASE)


def score(y_true, y_pred) -> dict[str, object]:
    """Accuracy, per-class and macro precision/recall/F1 and the confusion matrix.

    Macro averages use the classes that occur in ``y_true``, so a binary source
    such as RUSAD is not penalised for a neutral class it does not contain.
    """

    truth, predicted = list(y_true), list(y_pred)
    present = [label for label in LABELS if label in set(truth)]
    precision, recall, f1, support = precision_recall_fscore_support(
        truth, predicted, labels=list(LABELS), zero_division=0
    )
    index = [LABELS.index(label) for label in present]
    return {
        "n": len(truth),
        "accuracy": round(float(accuracy_score(truth, predicted)), 4),
        "macro_precision": round(float(np.mean(precision[index])), 4),
        "macro_recall": round(float(np.mean(recall[index])), 4),
        "macro_f1": round(float(np.mean(f1[index])), 4),
        "per_class": {
            label: {
                "precision": round(float(precision[i]), 4),
                "recall": round(float(recall[i]), 4),
                "f1": round(float(f1[i]), 4),
                "support": int(support[i]),
            }
            for i, label in enumerate(LABELS)
        },
        "confusion_matrix": {
            "labels": list(LABELS),
            "rows_true_columns_predicted": confusion_matrix(truth, predicted, labels=list(LABELS)).tolist(),
        },
    }


def macro_f1(y_true, y_pred) -> float:
    return float(f1_score(list(y_true), list(y_pred), average="macro", labels=list(LABELS), zero_division=0))


def macro_f1_interval(y_true, y_pred, *, rounds: int = 500, seed: int = 42) -> list[float] | None:
    truth, predicted = np.asarray(y_true), np.asarray(y_pred)
    if len(truth) < 10:
        return None
    generator = np.random.default_rng(seed)
    values = []
    for _ in range(rounds):
        sample = generator.integers(0, len(truth), len(truth))
        values.append(macro_f1(truth[sample], predicted[sample]))
    return [round(float(np.quantile(values, 0.025)), 4), round(float(np.quantile(values, 0.975)), 4)]


def evaluate_split(frame: pd.DataFrame, predictions: list[str], *, with_interval: bool) -> dict[str, object]:
    """Overall metrics plus per-source, per-language and negation slices."""

    frame = frame.reset_index(drop=True).assign(prediction=list(predictions))
    result: dict[str, object] = {"overall": score(frame["label"], frame["prediction"])}
    if with_interval:
        result["overall"]["macro_f1_ci95"] = macro_f1_interval(frame["label"], frame["prediction"])
    result["by_source"] = {
        str(name): score(group["label"], group["prediction"]) for name, group in frame.groupby("source")
    }
    result["by_language"] = {
        str(name): score(group["label"], group["prediction"])
        for name, group in frame.groupby("language")
        if len(group) >= 30
    }
    negated = frame["text"].str.contains(NEGATION)
    result["negation_slice"] = score(frame.loc[negated, "label"], frame.loc[negated, "prediction"])
    return result
