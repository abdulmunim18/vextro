"""Labelled review data for the multilingual (English / Roman Urdu) classifier.

Sources, all real text:

* ``uci_roman_urdu`` - UCI "Roman Urdu Data Set" (id 458), 3 classes, human labels.
* ``rusad`` - UCI "RUSAD" (id 854), positive/negative, human labels (CC BY 4.0).
* ``amazon_2023_english`` - Amazon Reviews 2023 (McAuley Lab), star ratings used
  as weak labels (1-2 negative, 3 neutral, 4-5 positive).
* ``vextro_reviews`` - review text exported from the VEXTRO database, star
  ratings used as weak labels. Seed reviews are not exported.

Protocol: copies of a comment are removed across sources, each source is split
70/15/15 (stratified, seed 42), and any training row that matches a validation
or test comment after spelling normalization is dropped. The datasets are not
stored in the repository; point ``VEXTRO_ML_DATA`` at the folder that holds
``roman_urdu_458/``, ``rusad_854/``, ``amazon_2023/`` and ``vextro_reviews/``.
"""

from __future__ import annotations

import gzip
import html
import io
import json
import os
import re
import unicodedata
import zipfile
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split

from sentiment.language import detect_language
from sentiment.text_normalization import clean_text, duplicate_key

LABELS = ("negative", "neutral", "positive")
SEED = 42
ML_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = ML_ROOT / "datasets" / "sentiment_multilingual"
AMAZON_PER_CLASS = 2500

_LABEL_MAP = {
    "positive": "positive", "pos": "positive", "p": "positive", "1": "positive",
    "negative": "negative", "neg": "negative", "n": "negative", "neative": "negative",
    "-1": "negative", "0": "negative",
    "neutral": "neutral", "neu": "neutral",
}
_TABLE_SUFFIXES = (".csv", ".txt", ".tsv", ".xlsx")
_WHITESPACE = re.compile(r"\s+")
_URL = re.compile(r"https?://\S+", re.IGNORECASE)
_ZERO_WIDTH = re.compile("[​-‏﻿]")
_REPEATED_PUNCTUATION = re.compile(r"([!?.,])\1{2,}")


def data_directory(explicit: Path | None = None) -> Path:
    if explicit is not None:
        return explicit
    configured = os.environ.get("VEXTRO_ML_DATA")
    return Path(configured) if configured else DEFAULT_DATA_DIR


def _read_table(name: str, payload: bytes) -> list[pd.DataFrame]:
    suffix = Path(name).suffix.lower()
    if suffix == ".xlsx":
        return [pd.read_excel(io.BytesIO(payload), header=None)]
    separator = "\t" if suffix in (".tsv", ".txt") else ","
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return [
                pd.read_csv(
                    io.BytesIO(payload),
                    header=None,
                    sep=separator,
                    encoding=encoding,
                    on_bad_lines="skip",
                    engine="python",
                    quoting=3 if separator == "\t" else 0,
                )
            ]
        except Exception:  # try the next encoding
            continue
    return []


def _read_any(path: Path) -> list[pd.DataFrame]:
    if path.suffix.lower() == ".zip":
        frames: list[pd.DataFrame] = []
        with zipfile.ZipFile(path) as archive:
            for member in archive.namelist():
                if member.lower().endswith(_TABLE_SUFFIXES):
                    frames.extend(_read_table(member, archive.read(member)))
        return frames
    return _read_table(path.name, path.read_bytes())


def _text_and_label(frame: pd.DataFrame) -> pd.DataFrame:
    """Find the label column (sentiment words) and the text column (longest)."""

    best_column, best_hits = None, 0
    for column in frame.columns:
        hits = frame[column].astype(str).str.strip().str.lower().isin(_LABEL_MAP).sum()
        if hits > best_hits:
            best_column, best_hits = column, hits
    if best_column is None or best_hits < len(frame) * 0.5:
        return pd.DataFrame(columns=["text", "label"])
    others = [column for column in frame.columns if column != best_column]
    text_column = max(others, key=lambda column: frame[column].astype(str).str.len().mean())
    out = pd.DataFrame(
        {
            "text": frame[text_column].astype(str),
            "label": frame[best_column].astype(str).str.strip().str.lower().map(_LABEL_MAP),
        }
    )
    return out.dropna()


def _load_labelled_folder(directory: Path) -> pd.DataFrame | None:
    if not directory.exists():
        return None
    frames = [
        _text_and_label(raw)
        for path in sorted(directory.iterdir())
        if path.is_file() and not path.name.startswith("_extracted_")
        for raw in _read_any(path)
    ]
    if not frames:
        return None
    combined = pd.concat(frames, ignore_index=True)
    return None if combined.empty else combined


def _load_amazon(directory: Path) -> pd.DataFrame | None:
    if not directory.exists():
        return None
    rows: list[tuple[str, float]] = []
    for path in sorted(directory.glob("*.jsonl.gz")):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                for line in handle:
                    item = json.loads(line)
                    text = f"{item.get('title') or ''}. {item.get('text') or ''}".strip(". ")
                    rating = item.get("rating")
                    if text and rating is not None and 12 <= len(text) <= 1200:
                        rows.append((text, float(rating)))
        except (OSError, EOFError, json.JSONDecodeError):
            continue  # a truncated download simply contributes fewer rows
    if not rows:
        return None
    frame = pd.DataFrame(rows, columns=["text", "rating"])
    frame["label"] = pd.cut(frame["rating"], bins=[0, 2, 3, 5], labels=list(LABELS)).astype(object)
    frame = frame.dropna(subset=["label"]).drop_duplicates(subset=["text"])
    sampled = pd.concat(
        group.sample(min(len(group), AMAZON_PER_CLASS), random_state=SEED)
        for _label, group in frame.groupby("label", sort=True)
    )
    return sampled[["text", "label"]]


def _load_vextro(directory: Path) -> pd.DataFrame | None:
    path = directory / "reviews.csv"
    if not path.exists():
        return None
    frame = pd.read_csv(path)
    if frame.empty:
        return None
    rating = pd.to_numeric(frame["rating"], errors="coerce").fillna(0)
    frame["label"] = pd.cut(rating, bins=[0, 2, 3, 5], labels=list(LABELS)).astype(object)
    frame = frame.rename(columns={"review_text": "text"}).dropna(subset=["label"])
    return frame[["text", "label"]]


def _split_text(raw: object) -> str:
    """Cleaning used to assign rows to splits (kept stable across versions)."""

    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return ""
    text = unicodedata.normalize("NFKC", html.unescape(str(raw)))
    text = _ZERO_WIDTH.sub("", text)
    text = _URL.sub(" ", text)
    text = _REPEATED_PUNCTUATION.sub(r"\1\1", text)
    return _WHITESPACE.sub(" ", text).strip()


def _punctuation_key(text: str) -> str:
    return re.sub(r"[\W_]+", " ", str(text).lower()).strip() or str(text)


def _assign_splits(frame: pd.DataFrame, source: str) -> pd.DataFrame:
    frame = frame.copy()
    frame["split_text"] = frame["text"].map(_split_text)
    frame = frame[frame["split_text"].str.len() >= 2]
    frame = frame.drop_duplicates(subset=["split_text"])
    frame["source"] = source
    counts = frame["label"].value_counts()
    stratify = frame["label"] if (counts.min() >= 3 and len(counts) > 1) else None
    if len(frame) < 10:
        frame["split"] = "test"
        return frame
    train, rest = train_test_split(frame, test_size=0.30, random_state=SEED, stratify=stratify)
    rest_counts = rest["label"].value_counts()
    rest_stratify = rest["label"] if (stratify is not None and rest_counts.min() >= 2) else None
    validation, test = train_test_split(rest, test_size=0.50, random_state=SEED, stratify=rest_stratify)
    return pd.concat(
        [train.assign(split="train"), validation.assign(split="validation"), test.assign(split="test")]
    )


def build_dataset(data_dir: Path | None = None) -> pd.DataFrame:
    """All sources with columns text, label, source, split and language."""

    root = data_directory(data_dir)
    sources: dict[str, pd.DataFrame] = {}
    for name, loaded in (
        ("uci_roman_urdu", _load_labelled_folder(root / "roman_urdu_458")),
        ("rusad", _load_labelled_folder(root / "rusad_854")),
        ("amazon_2023_english", _load_amazon(root / "amazon_2023")),
        ("vextro_reviews", _load_vextro(root / "vextro_reviews")),
    ):
        if loaded is not None and not loaded.empty:
            sources[name] = loaded
    if not sources:
        raise FileNotFoundError(f"No labelled review data was found under {root}.")

    seen: set[str] = set()
    frames = []
    for name, frame in sources.items():
        keys = frame["text"].map(lambda value: _punctuation_key(_split_text(value)))
        keep = ~keys.isin(seen) & ~keys.duplicated()
        seen.update(keys[keep])
        frames.append(_assign_splits(frame[keep], name))
    data = pd.concat(frames, ignore_index=True)

    data["duplicate_key"] = data["split_text"].map(duplicate_key)
    held_out = set(data.loc[data["split"] != "train", "duplicate_key"])
    is_train = data["split"] == "train"
    leaked = is_train & data["duplicate_key"].isin(held_out)
    repeated = is_train & ~leaked & data["duplicate_key"].where(is_train).duplicated()
    # The held-out splits too: no comment both chooses the model and reports it,
    # and none is scored twice. This removes no training rows.
    validation_keys = set(data.loc[data["split"] == "validation", "duplicate_key"])
    shared = (data["split"] == "test") & data["duplicate_key"].isin(validation_keys)
    held_repeats = ~is_train & ~shared & data[["split", "duplicate_key"]].duplicated()
    data.attrs["train_rows_removed_as_near_duplicates_of_held_out"] = int(leaked.sum())
    data.attrs["train_rows_removed_as_repeats"] = int(repeated.sum())
    data.attrs["test_rows_removed_as_near_duplicates_of_validation"] = int(shared.sum())
    data.attrs["held_out_rows_removed_as_repeats"] = int(held_repeats.sum())
    data = data[~(leaked | repeated | shared | held_repeats)].copy()

    data["text"] = [clean_text(value) or fallback for value, fallback in zip(data["text"], data["split_text"])]
    data["language"] = data["text"].map(detect_language)
    check_no_leakage(data)
    return data.drop(columns=["split_text"]).reset_index(drop=True)


def check_no_leakage(data: pd.DataFrame) -> None:
    """Raise if a normalized comment appears in more than one split."""

    overlap = int((data.groupby("duplicate_key")["split"].nunique() > 1).sum())
    if overlap:
        raise AssertionError(f"{overlap} comments appear in more than one split.")


def describe(data: pd.DataFrame) -> dict[str, object]:
    return {
        "rows": int(len(data)),
        "removed": {key: int(value) for key, value in data.attrs.items()},
        "sources": {
            source: {
                "rows": int(len(group)),
                "splits": group["split"].value_counts().to_dict(),
                "labels": group["label"].value_counts().to_dict(),
                "languages": group["language"].value_counts().to_dict(),
                "label_type": "human" if source in ("uci_roman_urdu", "rusad") else "weak_star_rating",
            }
            for source, group in data.groupby("source")
        },
    }
