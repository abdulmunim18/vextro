"""Score every sentiment candidate on the same held-out reviews and pick one.

The ensemble weight and the model the application serves are chosen on the
validation split only. The test split is scored once, for the report. The
zero-shot XLM-R (the pretrained base, not fine-tuned here) is measured for
comparison and is never served. Writes ``evaluation.json`` (all measurements)
and ``selection.json`` (read by ``sentiment.classifier``).

    python -m sentiment.evaluate_multilingual      (from the ml/ folder)
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from sentiment.classifier import (
    ARTIFACT_DIR,
    BERT_DIR,
    LABELS,
    SELECTION_PATH,
    TFIDF_DIR,
    XLMR_DIR,
    required_files,
)
from sentiment.evaluation_metrics import evaluate_split, macro_f1
from sentiment.multilingual_data import build_dataset, describe
from sentiment.text_normalization import duplicate_key

EVALUATION_PATH = ARTIFACT_DIR / "evaluation.json"
BERT_TRAINING_FILE = (
    Path(__file__).resolve().parents[1] / "datasets" / "amazon_cell_phones" / "prepared" / "reviews_train.csv"
)
WEIGHTS = [round(0.05 * step, 2) for step in range(21)]  # XLM-R share of the ensemble
CHEAPEST_FIRST = ("tfidf", "bert_english", "xlmr", "ensemble")
LATENCY_SAMPLE = 200

Probabilities = Callable[[list[str]], np.ndarray]


def _bert() -> Probabilities:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    from sentiment.models import predict_texts

    tokenizer = AutoTokenizer.from_pretrained(BERT_DIR)
    model = AutoModelForSequenceClassification.from_pretrained(BERT_DIR)
    device = torch.device("cpu")

    def probabilities(texts: list[str]) -> np.ndarray:
        order = sorted(range(len(texts)), key=lambda index: len(texts[index]))
        output = np.zeros((len(texts), len(LABELS)))
        predicted = predict_texts([texts[i] for i in order], model, tokenizer, device, batch_size=32)
        for index, row in zip(order, predicted):
            output[index] = [row[f"{label}_probability"] for label in LABELS]
        return output

    return probabilities


def _tfidf() -> Probabilities:
    from sentiment.multilingual_tfidf import TfidfSentiment

    return TfidfSentiment.load(TFIDF_DIR).predict_proba


def _xlmr() -> Probabilities:
    from sentiment.xlmr import XLMRSentiment

    return XLMRSentiment(XLMR_DIR).predict_proba


def _zero_shot() -> Probabilities:
    from sentiment.xlmr import XLMRSentiment

    return XLMRSentiment().predict_proba  # the pretrained base from the local cache


def _labels(probabilities: np.ndarray) -> list[str]:
    return [LABELS[index] for index in probabilities.argmax(axis=1)]


def _latency(predict: Probabilities, texts: list[str]) -> float:
    started = time.perf_counter()
    predict(texts)
    return round((time.perf_counter() - started) / len(texts) * 1000, 2)


def _difference_interval(truth: np.ndarray, first: list[str], second: list[str], *, rounds: int = 1000) -> dict:
    """Paired bootstrap of the test macro-F1 difference (first minus second)."""

    first_array, second_array = np.asarray(first), np.asarray(second)
    generator = np.random.default_rng(42)
    values = []
    for _ in range(rounds):
        sample = generator.integers(0, len(truth), len(truth))
        values.append(macro_f1(truth[sample], first_array[sample]) - macro_f1(truth[sample], second_array[sample]))
    return {
        "difference": round(macro_f1(truth, first_array) - macro_f1(truth, second_array), 4),
        "ci95": [round(float(np.quantile(values, 0.025)), 4), round(float(np.quantile(values, 0.975)), 4)],
    }


def _bert_overlap(held_out: pd.DataFrame) -> dict[str, object]:
    if not BERT_TRAINING_FILE.is_file():
        return {"checked": False, "reason": "BERT training file is not available"}
    trained = pd.read_csv(BERT_TRAINING_FILE, usecols=["model_text"])["model_text"].astype(str)
    keys = set(trained.map(duplicate_key))
    return {"checked": True, "held_out_rows_also_in_bert_training": int(held_out["duplicate_key"].isin(keys).sum())}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sentiment.evaluate_multilingual")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args(argv)

    import torch

    torch.set_num_threads(args.threads)
    data = build_dataset(args.data_dir)
    train = data[data["split"] == "train"]
    validation = data[data["split"] == "validation"].reset_index(drop=True)
    test = data[data["split"] == "test"].reset_index(drop=True)
    print(f"train {len(train)}, validation {len(validation)}, test {len(test)}", flush=True)

    loaders = {"tfidf": _tfidf, "bert_english": _bert, "xlmr": _xlmr}
    predictors = {
        name: loader() for name, loader in loaders.items() if all(path.is_file() for path in required_files(name))
    }
    probabilities: dict[str, dict[str, np.ndarray]] = {}
    latency: dict[str, float] = {}
    sample = test["text"].sample(min(LATENCY_SAMPLE, len(test)), random_state=42).tolist()
    for name, predict in predictors.items():
        started = time.perf_counter()
        probabilities[name] = {
            "validation": predict(validation["text"].tolist()),
            "test": predict(test["text"].tolist()),
        }
        latency[name] = _latency(predict, sample)
        print(f"{name}: scored in {time.perf_counter() - started:.0f}s", flush=True)

    weight_scores: dict[str, float] = {}
    weight = None
    if "xlmr" in probabilities and "tfidf" in probabilities:
        for candidate in WEIGHTS:
            mixed = candidate * probabilities["xlmr"]["validation"] + (1 - candidate) * probabilities["tfidf"]["validation"]
            weight_scores[f"{candidate:.2f}"] = round(macro_f1(validation["label"], _labels(mixed)), 4)
        weight = max(WEIGHTS, key=lambda value: (weight_scores[f"{value:.2f}"], -value))
        probabilities["ensemble"] = {
            split: weight * probabilities["xlmr"][split] + (1 - weight) * probabilities["tfidf"][split]
            for split in ("validation", "test")
        }
        latency["ensemble"] = round(latency["xlmr"] + latency["tfidf"], 2)

    majority = train["label"].mode().iloc[0]
    results: dict[str, object] = {
        "majority_class_baseline": {
            "label": majority,
            "validation": evaluate_split(validation, [majority] * len(validation), with_interval=False),
            "test": evaluate_split(test, [majority] * len(test), with_interval=True),
        }
    }
    predictions: dict[str, list[str]] = {}
    for name, split_probabilities in probabilities.items():
        predictions[name] = _labels(split_probabilities["test"])
        results[name] = {
            "validation": evaluate_split(validation, _labels(split_probabilities["validation"]), with_interval=False),
            "test": evaluate_split(test, predictions[name], with_interval=True),
            "milliseconds_per_review_cpu": latency[name],
        }

    validation_scores = {name: results[name]["validation"]["overall"]["macro_f1"] for name in probabilities}
    order = sorted(validation_scores, key=lambda name: (-validation_scores[name], CHEAPEST_FIRST.index(name)))
    selected = order[0]
    truth = test["label"].to_numpy()
    comparisons = {
        f"{selected}_minus_{other}": _difference_interval(truth, predictions[selected], predictions[other])
        for other in order[1:]
    }

    try:
        zero_shot = _zero_shot()
    except OSError as error:
        results["xlmr_zero_shot"] = {"available": False, "reason": str(error)[:200]}
    else:
        zero_validation = _labels(zero_shot(validation["text"].tolist()))
        predictions["xlmr_zero_shot"] = _labels(zero_shot(test["text"].tolist()))
        results["xlmr_zero_shot"] = {
            "validation": evaluate_split(validation, zero_validation, with_interval=False),
            "test": evaluate_split(test, predictions["xlmr_zero_shot"], with_interval=True),
        }
        comparisons[f"{selected}_minus_xlmr_zero_shot"] = _difference_interval(
            truth, predictions[selected], predictions["xlmr_zero_shot"]
        )
        print("xlmr_zero_shot: scored", flush=True)

    generated = datetime.now(timezone.utc).isoformat()
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    EVALUATION_PATH.write_text(
        json.dumps(
            {
                "generated_at": generated,
                "data": describe(data),
                "selection_rule": "highest validation macro-F1; ties go to the cheaper model",
                "ensemble_weight_search_validation": weight_scores,
                "ensemble_xlmr_weight": weight,
                "selected": selected,
                "candidates": results,
                "test_macro_f1_differences": comparisons,
                "bert_training_overlap": _bert_overlap(pd.concat([validation, test])),
                "threads": args.threads,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    SELECTION_PATH.write_text(
        json.dumps(
            {
                "generated_at": generated,
                "criterion": "validation macro-F1",
                "selected": selected,
                "order": order,
                "ensemble_xlmr_weight": weight,
                "validation_macro_f1": validation_scores,
                "test_macro_f1": {name: results[name]["test"]["overall"]["macro_f1"] for name in probabilities},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    for name in order:
        overall = results[name]["test"]["overall"]
        print(
            f"{name:>13}: validation macro-F1 {validation_scores[name]:.4f} | test macro-F1 {overall['macro_f1']:.4f} "
            f"accuracy {overall['accuracy']:.4f} | {latency[name]} ms/review",
            flush=True,
        )
    print(f"selected: {selected}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
