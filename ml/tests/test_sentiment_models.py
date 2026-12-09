"""Module 6.5: which model serves reviews, and Roman Urdu aspect handling."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from sentiment import classifier, models
from sentiment.aspects import evidence_clauses, split_aspect_clauses
from sentiment.evaluate_aspects import read_labels
from sentiment.evaluate_aspects import score as score_aspects
from sentiment.multilingual_data import build_dataset
from sentiment.multilingual_tfidf import TfidfSentiment
from sentiment.service import ReviewNlpError
from sentiment.summarize import _join_sentences
from shared.model_cache import drop_cached

ML_ROOT = Path(__file__).resolve().parents[1]
REAL_TFIDF = classifier.TFIDF_DIR


@pytest.fixture(autouse=True)
def fresh_cache():
    drop_cached()
    yield
    drop_cached()


def _artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    selection: dict | None = None,
    xlmr: bool = False,
    tfidf: Path | None = None,
) -> None:
    xlmr_dir = tmp_path / "xlmr"
    if xlmr:
        xlmr_dir.mkdir()
        (xlmr_dir / "config.json").write_text("{}", encoding="utf-8")
        (xlmr_dir / "model.safetensors").write_bytes(b"0")
    selection_path = tmp_path / "selection.json"
    if selection is not None:
        selection_path.write_text(json.dumps(selection), encoding="utf-8")
    monkeypatch.setattr(classifier, "SELECTION_PATH", selection_path)
    monkeypatch.setattr(classifier, "XLMR_DIR", xlmr_dir)
    monkeypatch.setattr(classifier, "TFIDF_DIR", tfidf or tmp_path / "tfidf")
    monkeypatch.setattr(classifier, "BERT_DIR", tmp_path / "bert")


class _Fixed:
    def __init__(self, probabilities: list[float]) -> None:
        self.probabilities = np.array(probabilities)

    def predict_proba(self, texts: list[str]) -> np.ndarray:
        return np.tile(self.probabilities, (len(texts), 1))


@pytest.mark.parametrize(("weight", "label"), [(0.25, "positive"), (0.75, "negative")])
def test_the_ensemble_mixes_both_models_by_the_measured_weight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, weight: float, label: str
) -> None:
    tfidf_dir = tmp_path / "tfidf"
    tfidf_dir.mkdir()
    (tfidf_dir / "model.joblib").write_bytes(b"0")
    _artifacts(
        tmp_path,
        monkeypatch,
        selection={"order": ["ensemble", "tfidf"], "ensemble_xlmr_weight": weight},
        xlmr=True,
        tfidf=tfidf_dir,
    )
    import sentiment.xlmr

    monkeypatch.setattr(sentiment.xlmr, "XLMRSentiment", lambda _source: _Fixed([0.8, 0.1, 0.1]))
    monkeypatch.setattr(TfidfSentiment, "load", classmethod(lambda _cls, _path: _Fixed([0.0, 0.0, 1.0])))

    predict, meta = classifier.load_classifier()

    assert meta["name"] == "ensemble"
    assert meta["xlmr_weight"] == weight
    prediction = predict(["anything"])[0]
    assert prediction["predicted_sentiment"] == label
    assert prediction["negative_probability"] == pytest.approx(weight * 0.8)


def test_missing_xlmr_weights_fall_back_to_tfidf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _artifacts(
        tmp_path,
        monkeypatch,
        selection={"order": ["ensemble", "xlmr", "tfidf"], "ensemble_xlmr_weight": 0.5},
        tfidf=REAL_TFIDF,
    )
    predict, meta = classifier.load_classifier()

    assert meta["name"] == "tfidf"
    assert meta["skipped"] == {"ensemble": "model files not found", "xlmr": "model files not found"}
    labels = [
        row["predicted_sentiment"]
        for row in predict(
            [
                "The camera quality is excellent and I love this phone.",
                "Terrible product, it broke after two days. Waste of money.",
                "Bohat acha phone hai, camera zabardast hai.",
                "Bilkul bekar mobile, paisay zaya ho gaye.",
            ]
        )
    ]
    assert labels == ["positive", "negative", "positive", "negative"]


def test_a_broken_artifact_is_skipped_and_no_model_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tfidf_dir = tmp_path / "tfidf"
    tfidf_dir.mkdir()
    (tfidf_dir / "model.joblib").write_bytes(b"not a model")
    _artifacts(tmp_path, monkeypatch, tfidf=tfidf_dir)

    with pytest.raises(ReviewNlpError, match="not found"):
        classifier.load_classifier()
    assert classifier.candidate_order(classifier.load_selection()) == ["tfidf", "bert_english"]


def test_the_application_runs_without_pytorch() -> None:
    script = (
        # Imports of torch and transformers fail as on a machine without them.
        # (Putting None in sys.modules would break SciPy's own torch checks.)
        "import sys\n"
        "class Blocked:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in ('torch', 'transformers'):\n"
        "            raise ModuleNotFoundError(name)\n"
        "sys.meta_path.insert(0, Blocked())\n"
        "from sentiment.models import analyze_with_saved_models\n"
        "result = analyze_with_saved_models(1, ['Terrible phone, it stopped working after one day.'])\n"
        "print(result['models']['sentiment']['name'], result['summary_source'], result['overall_sentiment'])\n"
    )
    completed = subprocess.run(
        [sys.executable, "-W", "ignore", "-c", script],
        cwd=ML_ROOT,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stderr[-2000:]
    assert completed.stdout.split() == ["tfidf", "extractive", "negative"]


def _fake_classifier(monkeypatch: pytest.MonkeyPatch) -> None:
    def predict(texts: list[str]) -> list[dict[str, float | str]]:
        return [
            {
                "predicted_sentiment": "positive",
                "positive_probability": 0.9,
                "neutral_probability": 0.05,
                "negative_probability": 0.05,
            }
            for _text in texts
        ]

    monkeypatch.setattr(models, "load_classifier", lambda: (predict, {"name": "tfidf"}))


def test_a_missing_summarizer_keeps_the_extractive_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_classifier(monkeypatch)

    def missing(**_kwargs):
        raise OSError("weights are not in the local cache")

    monkeypatch.setattr(models, "_SUMMARIZER", None)
    monkeypatch.setattr(models, "load_summarizer", missing)

    result = models.analyze_with_saved_models(3, ["The screen is sharp and the camera is great for the price."])

    assert result["summary_source"] == "extractive"
    assert result["summary"]
    assert result["models"]["summarizer"]["available"] is False
    assert any("not installed" in note for note in result["limitations"])


def test_roman_urdu_reviews_are_not_sent_to_the_english_summarizer(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_classifier(monkeypatch)

    def forbidden():
        raise AssertionError("DistilBART must not read Roman Urdu")

    monkeypatch.setattr(models, "_summarizer", forbidden)

    result = models.analyze_with_saved_models(
        3, ["Bohat acha phone hai aur camera bhi zabardast hai", "Delivery bohat jaldi mili thi, shukriya"]
    )

    assert result["summary_source"] == "extractive"
    assert result["models"]["summarizer"]["used"] is False
    assert "available" not in result["models"]["summarizer"]


@pytest.mark.parametrize(
    ("review", "expected"),
    [
        (
            "Quality achi hai lekin delivery bohat late thi",
            {"quality": ["Quality achi hai"], "shipping": ["delivery bohat late thi"]},
        ),
        (
            "Phone 2 din baad band ho gaya magar camera zabardast tha",
            {"durability": ["Phone 2 din baad band ho gaya"], "quality": ["camera zabardast tha"]},
        ),
        (
            "Awaz clear nahi aur parcel der se mila",
            {"quality": ["Awaz clear nahi"], "shipping": ["parcel der se mila"]},
        ),
        (
            "zabardast phone hy.Fast delivery ony in 2 days",
            {"shipping": ["Fast delivery ony in 2 days"]},
        ),
        ("Rs.5000 e.g. the price is fine", {}),
    ],
)
def test_roman_urdu_aspects_are_found(review: str, expected: dict[str, list[str]]) -> None:
    clauses = split_aspect_clauses(review)
    found = {
        aspect: evidence_clauses(aspect, clauses)
        for aspect in ("quality", "shipping", "durability")
        if evidence_clauses(aspect, clauses)
    }
    assert found == expected


def test_a_battery_that_died_is_a_durability_complaint() -> None:
    clauses = split_aspect_clauses("The screen is great but the battery died in a week.")

    assert evidence_clauses("durability", clauses) == ["the battery died in a week."]
    assert evidence_clauses("quality", clauses) == ["The screen is great"]


def test_unpunctuated_reviews_stay_separate_sentences_in_the_summary() -> None:
    joined = _join_sentences(["acha phone hai", "delivery late thi,", "Great!", 'They said "ok."'])

    assert joined == 'acha phone hai. delivery late thi. Great! They said "ok."'
    assert _join_sentences(["Great phone"]) == "Great phone"


def test_one_comment_never_appears_in_two_splits_or_twice_in_a_held_out_split(tmp_path: Path) -> None:
    labels = ("positive", "negative", "neutral")
    rows = []
    for number in range(150):
        label = labels[number % 3]
        # Two spellings of one comment: only normalization shows they are the same.
        rows += [f"phone {number} bohat acha hai,{label}", f"phone {number} bohot achaaa hai!!,{label}"]
    folder = tmp_path / "roman_urdu_458"
    folder.mkdir()
    (folder / "reviews.csv").write_text("\n".join(rows), encoding="utf-8")

    data = build_dataset(tmp_path)

    assert data.groupby("duplicate_key")["split"].nunique().max() == 1
    assert not data.loc[data["split"] != "train", "duplicate_key"].duplicated().any()
    assert data.attrs["test_rows_removed_as_near_duplicates_of_validation"] > 0
    assert len(data) == data["duplicate_key"].nunique()


def test_aspect_scoring_counts_only_labelled_rows(tmp_path: Path) -> None:
    sheet = tmp_path / "labels.csv"
    sheet.write_text(
        "id,source,review,quality,shipping,durability,done\n"
        "1,a,x,positive,,,y\n"
        "2,a,y,,Negative,,yes\n"
        "3,a,z,negative,,,\n",
        encoding="utf-8",
    )
    rows = read_labels(sheet)
    made = [
        {"quality": "positive", "shipping": "negative", "durability": "not_mentioned"},
        {"quality": "not_mentioned", "shipping": "positive", "durability": "not_mentioned"},
    ]

    report = score_aspects(rows, made)

    assert report["labelled_reviews"] == 2
    assert report["quality"]["sentiment_accuracy"] == 1.0
    assert report["shipping"]["detection_precision"] == 0.5
    assert report["shipping"]["detection_recall"] == 1.0
    assert report["shipping"]["sentiment_accuracy"] == 0.0
    assert report["durability"]["sentiment_accuracy"] is None
