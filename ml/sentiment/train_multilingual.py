"""Train and select the TF-IDF sentiment model on validation data.

Compares character n-grams alone with added word n-grams, with and without
Roman Urdu spelling normalization, over a small grid of regularisation values.
Selection uses validation macro-F1 only; the test split is scored once, for the
chosen configuration, by ``evaluate_multilingual``.

    python -m sentiment.train_multilingual          (from the ml/ folder)
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from sentiment.evaluation_metrics import evaluate_split
from sentiment.multilingual_data import ML_ROOT, SEED, build_dataset, describe
from sentiment.multilingual_tfidf import TfidfSentiment, build_pipeline

ARTIFACT_DIR = ML_ROOT / "artifacts" / "sentiment_multilingual"

CONFIGURATIONS = {
    "characters": {"words": False, "normalize": False},
    "characters_normalized": {"words": False, "normalize": True},
    "characters_words": {"words": True, "normalize": False},
    "characters_words_normalized": {"words": True, "normalize": True},
}
REGULARISATION = (1.0, 2.0, 4.0, 8.0)


def run(data_dir: Path | None = None, *, output_dir: Path = ARTIFACT_DIR) -> dict[str, object]:
    data = build_dataset(data_dir)
    train = data[data["split"] == "train"]
    validation = data[data["split"] == "validation"]

    trials = []
    best: tuple[float, str, float, TfidfSentiment] | None = None
    for name, options in CONFIGURATIONS.items():
        for C in REGULARISATION:
            started = time.perf_counter()
            model = TfidfSentiment(build_pipeline(C=C, seed=SEED, **options).fit(train["text"], train["label"]))
            result = evaluate_split(validation, model.predict_labels(validation["text"].tolist()), with_interval=False)
            row = {
                "configuration": name,
                "C": C,
                "validation_macro_f1": result["overall"]["macro_f1"],
                "validation_negation_macro_f1": result["negation_slice"]["macro_f1"],
                "validation_roman_urdu_macro_f1": result["by_language"].get("roman_ur", {}).get("macro_f1"),
                "seconds": round(time.perf_counter() - started, 1),
            }
            trials.append(row)
            print(json.dumps(row), flush=True)
            if best is None or row["validation_macro_f1"] > best[0]:
                best = (row["validation_macro_f1"], name, C, model)

    assert best is not None
    score, name, C, model = best
    model.save(output_dir / "tfidf", {"configuration": name, "C": C, "validation_macro_f1": score})
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "seed": SEED,
        "data": describe(data),
        "selection_rule": "highest validation macro-F1",
        "selected": {"configuration": name, "C": C, "validation_macro_f1": score},
        "trials": trials,
    }
    (output_dir / "tfidf_selection.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sentiment.train_multilingual")
    parser.add_argument("--data-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    report = run(args.data_dir)
    print("selected", report["selected"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
