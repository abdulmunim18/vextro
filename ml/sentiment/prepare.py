"""Prepare the Amazon cell-phone reviews for a later sentiment model.

The star rating is turned into a weak label. No BERT model is trained here.
"""

from __future__ import annotations

import json
import random
import re
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

import pandas as pd
from langdetect import DetectorFactory, LangDetectException, detect_langs

from sentiment.plots import save_review_figures

DetectorFactory.seed = 0

ML_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_DIR = ML_ROOT / "datasets" / "amazon_cell_phones"
DEFAULT_OUTPUT_DIR = DEFAULT_SOURCE_DIR / "prepared"
DEFAULT_REPORT_PATH = ML_ROOT / "artifacts" / "sentiment" / "inspection.json"
DEFAULT_FIGURE_DIR = ML_ROOT / "figures"

SOURCE = {
    "publisher": "Griko Nibras",
    "title": "Amazon Cell Phones Reviews",
    "license": "CC0: Public Domain",
    "kaggle_url": "https://www.kaggle.com/datasets/grikomsn/amazon-cell-phones-reviews",
    "downloaded_from": (
        "https://github.com/cycnc35/AMZ-Cellphone-Review/blob/master/"
        "amz_cellphone_review/data/reviews.csv"
    ),
    "items_downloaded_from": (
        "https://github.com/cycnc35/AMZ-Cellphone-Review/blob/master/"
        "amz_cellphone_review/data/items.csv"
    ),
    "download_note": (
        "This machine has no Kaggle credentials. The files used are the "
        "reviews.csv and items.csv committed in cycnc35/AMZ-Cellphone-Review, "
        "whose README names the Griko Nibras Kaggle dataset. The measured "
        "row count is the count in these files. It is not the 67,987-review "
        "figure quoted in secondary descriptions of the Kaggle page."
    ),
}

LABEL_SOURCE = "rating_1_2_negative_3_neutral_4_5_positive"
LABEL_NOTE = (
    "The sentiment label is a weak label derived from the star rating. "
    "It is not an independently verified human annotation of the text."
)
SPLIT_WEIGHTS = {"train": 0.70, "validation": 0.15, "test": 0.15}
SPLIT_SEED = 42
LANGUAGE_RELIABLE_CHARACTERS = 40
LANGUAGE_RELIABLE_PROBABILITY = 0.90
GENERIC_REVIEWER_NAMES = {"amazon customer"}

HTML_TAG_PATTERN = re.compile(
    r"</?(?:a|img|br|p|div|span|b|i|em|strong|ul|ol|li|html|body|script|"
    r"style|table|tr|td|th|h[1-6]|font|center|blockquote|hr|pre|code)\b[^>]*>",
    re.IGNORECASE,
)
WHITESPACE_PATTERN = re.compile(r"\s+", re.UNICODE)
LETTER_PATTERN = re.compile(r"[^\W\d_]", re.UNICODE)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag.lower() in {"script", "style"}:
            self._ignored_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._ignored_depth:
            self._ignored_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth:
            self.parts.append(data)


def clean_review_text(value: object) -> str | None:
    """Remove real HTML and extra whitespace without changing wording.

    Angle-bracket words such as ``<sigh>`` are review text. Only a known
    HTML tag is removed. Case, punctuation, emoji, and negation stay.
    """

    if value is None or _is_missing(value):
        return None
    text = unescape(str(value))
    if HTML_TAG_PATTERN.search(text):
        parser = _TextExtractor()
        parser.feed(text)
        parser.close()
        text = " ".join(parser.parts)
    cleaned = WHITESPACE_PATTERN.sub(" ", text).strip()
    return cleaned or None


def sentiment_label_from_rating(rating: int) -> str:
    """Map a 1–5 star rating to a weak sentiment label."""

    if rating in (1, 2):
        return "negative"
    if rating == 3:
        return "neutral"
    if rating in (4, 5):
        return "positive"
    raise ValueError(f"Rating must be an integer from 1 to 5. Received {rating}.")


def prepare_review_dataset(
    source_dir: Path | None = None,
    output_dir: Path | None = None,
    report_path: Path | None = None,
    figure_dir: Path | None = None,
) -> dict[str, object]:
    """Clean, label, and split the downloaded reviews. Return the report."""

    source = source_dir or DEFAULT_SOURCE_DIR
    destination = output_dir or DEFAULT_OUTPUT_DIR
    report_destination = report_path or DEFAULT_REPORT_PATH
    figures = figure_dir or DEFAULT_FIGURE_DIR

    reviews = pd.read_csv(source / "reviews.csv")
    items = pd.read_csv(source / "items.csv")
    raw_report = inspect_raw_reviews(reviews, items)
    prepared = build_prepared_reviews(reviews, items)
    report = {
        "source": SOURCE,
        "raw": raw_report,
        "fields_absent": ["review_id", "reviewer_id", "sentiment_label"],
        "label_rule": {
            "negative": "1-2 stars",
            "neutral": "3 stars",
            "positive": "4-5 stars",
            "label_source": LABEL_SOURCE,
            "note": LABEL_NOTE,
        },
        "preparation": prepared["preparation"],
        "output_dir": str(destination),
    }

    destination.mkdir(parents=True, exist_ok=True)
    _write_frame(prepared["clean"], destination / "reviews_clean.csv")
    for split_name in ("train", "validation", "test"):
        split_frame = prepared["clean"].loc[
            prepared["clean"]["split"] == split_name
        ]
        _write_frame(split_frame, destination / f"reviews_{split_name}.csv")
    excluded = prepared["clean"].loc[
        prepared["clean"]["split"] == "excluded_language"
    ]
    _write_frame(excluded, destination / "reviews_excluded_language.csv")

    report_destination.parent.mkdir(parents=True, exist_ok=True)
    report_destination.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )
    report["figures"] = save_review_figures(prepared["clean"], figures)
    report_destination.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )
    return report


def inspect_raw_reviews(
    reviews: pd.DataFrame,
    items: pd.DataFrame,
) -> dict[str, object]:
    """Summarize the files as downloaded, before cleaning."""

    body = reviews["body"]
    title = reviews["title"]
    body_missing = int(body.fillna("").str.strip().eq("").sum())
    title_missing = int(title.fillna("").str.strip().eq("").sum())
    both_missing = int(
        (
            title.fillna("").str.strip().eq("")
            & body.fillna("").str.strip().eq("")
        ).sum()
    )
    combined = (
        title.fillna("").str.strip() + " " + body.fillna("").str.strip()
    ).str.strip()
    word_counts = combined.str.split().str.len()
    product_counts = reviews.groupby("asin").size()
    parsed_dates = pd.to_datetime(reviews["date"], format="%B %d, %Y")
    ratings = {
        str(int(rating)): int(count)
        for rating, count in reviews["rating"].value_counts().sort_index().items()
    }
    return {
        "review_rows": int(len(reviews)),
        "review_columns": [str(column) for column in reviews.columns],
        "item_rows": int(len(items)),
        "item_columns": [str(column) for column in items.columns],
        "unique_products": int(reviews["asin"].nunique()),
        "products_in_item_file": int(items["asin"].nunique()),
        "review_products_missing_from_items": int(
            (~reviews["asin"].isin(set(items["asin"]))).sum()
        ),
        "missing_review_text_body": body_missing,
        "missing_review_title": title_missing,
        "missing_title_and_body": both_missing,
        "missing_reviewer_name": int(reviews["name"].isna().sum()),
        "missing_helpful_votes": int(reviews["helpfulVotes"].isna().sum()),
        "missing_rating": int(reviews["rating"].isna().sum()),
        "missing_date": int(reviews["date"].isna().sum()),
        "missing_product_id": int(reviews["asin"].isna().sum()),
        "exact_duplicate_rows": int(reviews.duplicated().sum()),
        "duplicate_product_reviewer_date_rating_text": int(
            reviews.duplicated(
                ["asin", "name", "date", "rating", "title", "body"]
            ).sum()
        ),
        "rating_counts": ratings,
        "review_date_min": parsed_dates.min().date().isoformat(),
        "review_date_max": parsed_dates.max().date().isoformat(),
        "body_characters": _numeric_summary(body.fillna("").str.len()),
        "combined_word_count": _numeric_summary(word_counts),
        "reviews_with_no_letter": int(
            (~combined.str.contains(LETTER_PATTERN)).sum()
        ),
        "bodies_with_a_known_html_tag": int(
            body.fillna("").str.contains(HTML_TAG_PATTERN).sum()
        ),
        "reviews_per_product": _numeric_summary(product_counts),
        "products_with_one_review": int((product_counts == 1).sum()),
        "verified_purchase_true": int(reviews["verified"].sum()),
        "verified_purchase_false": int((~reviews["verified"]).sum()),
        "reviewer_name_amazon_customer": int(
            reviews["name"].fillna("").str.strip().str.casefold().isin(
                GENERIC_REVIEWER_NAMES
            ).sum()
        ),
        "unique_reviewer_names": int(reviews["name"].nunique(dropna=True)),
        "brands": {
            str(brand): int(count)
            for brand, count in items["brand"].value_counts().items()
        },
    }


def build_prepared_reviews(
    reviews: pd.DataFrame,
    items: pd.DataFrame,
) -> dict[str, object]:
    """Return the cleaned frame and the preparation counts."""

    working = reviews.copy()
    working.insert(0, "source_row", range(1, len(working) + 1))
    brands = (
        items[["asin", "brand"]]
        .drop_duplicates("asin", keep="first")
        .rename(columns={"asin": "product_id", "brand": "brand"})
    )
    working["review_title"] = working["title"].map(clean_review_text)
    working["review_text"] = working["body"].map(clean_review_text)
    working["model_text"] = [
        _combine_text(title, body)
        for title, body in zip(
            working["review_title"],
            working["review_text"],
            strict=True,
        )
    ]
    before_text_filter = len(working)
    working = working.loc[
        working["model_text"].map(_has_letter)
    ].copy()
    removed_no_text = before_text_filter - len(working)

    working["review_date"] = pd.to_datetime(
        working["date"],
        format="%B %d, %Y",
    ).dt.date
    working["rating"] = working["rating"].astype(int)
    if not working["rating"].between(1, 5).all():
        raise ValueError("A rating outside 1–5 remained after loading.")
    working["sentiment_label"] = working["rating"].map(sentiment_label_from_rating)
    working["label_source"] = LABEL_SOURCE
    working["reviewer_name"] = working["name"].map(_clean_name)
    working["product_id"] = working["asin"].astype(str)
    working["verified_purchase"] = working["verified"].astype(bool)
    working["helpful_votes"] = pd.to_numeric(
        working["helpfulVotes"],
        errors="coerce",
    ).astype("Int64")
    working = working.merge(brands, on="product_id", how="left")

    duplicate_key = [
        "product_id",
        "reviewer_name",
        "review_date",
        "rating",
        "model_text",
    ]
    before_duplicates = len(working)
    working = working.drop_duplicates(duplicate_key, keep="first")
    removed_duplicates = before_duplicates - len(working)

    languages = _detect_languages(working["model_text"].tolist())
    working["language"] = [item[0] for item in languages]
    working["language_probability"] = [item[1] for item in languages]
    working["language_reliable"] = [
        len(text) >= LANGUAGE_RELIABLE_CHARACTERS
        and probability >= LANGUAGE_RELIABLE_PROBABILITY
        for text, probability in zip(
            working["model_text"],
            working["language_probability"],
            strict=True,
        )
    ]
    excluded = working["language_reliable"] & working["language"].ne("en")
    modeling = working.loc[~excluded].copy()
    modeling["split"] = assign_product_split(modeling["product_id"])
    working["split"] = "excluded_language"
    working.loc[modeling.index, "split"] = modeling["split"]

    prepared = working[
        [
            "source_row",
            "product_id",
            "brand",
            "reviewer_name",
            "rating",
            "review_date",
            "verified_purchase",
            "helpful_votes",
            "review_title",
            "review_text",
            "model_text",
            "sentiment_label",
            "label_source",
            "language",
            "language_probability",
            "language_reliable",
            "split",
        ]
    ].sort_values("source_row")
    return {
        "clean": prepared,
        "preparation": _preparation_report(
            prepared,
            removed_no_text,
            removed_duplicates,
        ),
    }


def assign_product_split(product_ids: pd.Series) -> pd.Series:
    """Assign every review of one product to the same split.

    Reviewer display names are not used. Many rows share the name
    "Amazon Customer", and the file has no reviewer id.
    """

    counts = product_ids.value_counts()
    order = list(counts.index)
    random.Random(SPLIT_SEED).shuffle(order)
    assigned = {name: 0 for name in SPLIT_WEIGHTS}
    mapping: dict[object, str] = {}
    for product_id in order:
        size = int(counts.loc[product_id])
        total = sum(assigned.values())
        if total == 0:
            split_name = "train"
        else:
            # Fill the split that is furthest below its target share.
            # Dividing by the target instead would park the largest products
            # in training and leave the other splits with only small products.
            split_name = min(
                SPLIT_WEIGHTS,
                key=lambda name: (
                    assigned[name] / total - SPLIT_WEIGHTS[name],
                    assigned[name],
                    name,
                ),
            )
        mapping[product_id] = split_name
        assigned[split_name] += size
    return product_ids.map(mapping)


def _preparation_report(
    prepared: pd.DataFrame,
    removed_no_text: int,
    removed_duplicates: int,
) -> dict[str, object]:
    modeling = prepared.loc[prepared["split"] != "excluded_language"]
    split_counts = {
        str(name): int(count)
        for name, count in prepared["split"].value_counts().items()
    }
    label_counts = _counts(prepared["sentiment_label"])
    split_labels = {
        str(split_name): _counts(group["sentiment_label"])
        for split_name, group in modeling.groupby("split")
    }
    product_sets = {
        str(split_name): set(group["product_id"])
        for split_name, group in modeling.groupby("split")
    }
    overlap = {
        f"{left}_{right}": len(product_sets[left] & product_sets[right])
        for left, right in (
            ("train", "validation"),
            ("train", "test"),
            ("validation", "test"),
        )
        if left in product_sets and right in product_sets
    }
    return {
        "removed_no_usable_text": removed_no_text,
        "removed_duplicate_reviews": removed_duplicates,
        "cleaned_rows": int(len(prepared)),
        "sentiment_label_counts": label_counts,
        "language_counts": _counts(prepared["language"]),
        "excluded_language_rows": int(
            (prepared["split"] == "excluded_language").sum()
        ),
        "language_rule": (
            "A review is excluded from the modeling splits only when it has "
            f"at least {LANGUAGE_RELIABLE_CHARACTERS} characters and "
            f"langdetect probability at least {LANGUAGE_RELIABLE_PROBABILITY} "
            "for a language other than English. Shorter text stays in the "
            "split because the detector is unreliable there. langdetect is "
            "not a human language annotation. Detection uses the first 500 "
            "characters and DetectorFactory.seed 0."
        ),
        "text_cleaning": (
            "HTML entities are decoded. Known HTML tags are removed and their "
            "visible text is kept. Angle-bracket words such as <sigh> stay. "
            "Whitespace is collapsed. Case, punctuation, emoji, and negation "
            "are not removed. Stopwords are not removed and the text is not "
            "stemmed or lowercased."
        ),
        "length_filter": (
            "A review is removed when the cleaned title and body together "
            "contain no letter. Short comments such as 'Great' are kept."
        ),
        "duplicate_rule": (
            "The first source row is kept for the same product, reviewer "
            "name, date, rating, and cleaned text. The same short phrase on "
            "two products is kept."
        ),
        "split_seed": SPLIT_SEED,
        "split_targets": SPLIT_WEIGHTS,
        "split_counts": split_counts,
        "split_label_counts": split_labels,
        "products_per_split": {
            name: len(values) for name, values in product_sets.items()
        },
        "shared_products_between_splits": overlap,
        "reviewer_name_overlap": _cross_split_reviewers(modeling),
        "model_text_words": _numeric_summary(
            modeling["model_text"].str.split().str.len()
        ),
    }


def _cross_split_reviewers(modeling: pd.DataFrame) -> dict[str, object]:
    names = modeling["reviewer_name"].fillna("").str.strip().str.casefold()
    usable = modeling.loc[
        ~names.eq("") & ~names.isin(GENERIC_REVIEWER_NAMES)
    ].copy()
    usable["reviewer_key"] = names.loc[usable.index]
    split_count = usable.groupby("reviewer_key")["split"].nunique()
    shared_names = set(split_count[split_count > 1].index)
    test_rows = usable.loc[usable["split"] == "test"]
    return {
        "names_in_more_than_one_split": len(shared_names),
        "test_rows_with_a_specific_name": int(len(test_rows)),
        "test_rows_whose_name_appears_in_another_split": int(
            test_rows["reviewer_key"].isin(shared_names).sum()
        ),
        "note": (
            "The file has display names, not reviewer ids. The same name can "
            "belong to different people, so these rows were not grouped. "
            "Blank names and Amazon Customer are excluded from this count."
        ),
    }


def _detect_languages(texts: list[str]) -> list[tuple[str, float]]:
    detected: list[tuple[str, float]] = []
    for index, text in enumerate(texts, start=1):
        try:
            guesses = detect_langs(text[:500])
        except LangDetectException:
            detected.append(("unknown", 0.0))
        else:
            best = guesses[0]
            detected.append((str(best.lang), round(float(best.prob), 4)))
        if index % 20000 == 0:
            print(f"Detected language for {index} reviews.", flush=True)
    return detected


def _combine_text(title: str | None, body: str | None) -> str | None:
    # pandas 3 reads a missing title as NaN, which is truthy and not text.
    parts = [part for part in (title, body) if isinstance(part, str) and part]
    if not parts:
        return None
    return "\n".join(parts)


def _has_letter(value: object) -> bool:
    return isinstance(value, str) and LETTER_PATTERN.search(value) is not None


def _clean_name(value: object) -> str | None:
    if _is_missing(value):
        return None
    cleaned = WHITESPACE_PATTERN.sub(" ", str(value)).strip()
    return cleaned or None


def _is_missing(value: object) -> bool:
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except TypeError:
        return False


def _counts(values: pd.Series) -> dict[str, int]:
    return {
        str(name): int(count)
        for name, count in values.value_counts().items()
    }


def _numeric_summary(values: pd.Series) -> dict[str, float | int]:
    described = values.astype(float).describe()
    return {
        "count": int(described["count"]),
        "min": float(described["min"]),
        "p25": float(described["25%"]),
        "median": float(described["50%"]),
        "p75": float(described["75%"]),
        "max": float(described["max"]),
        "mean": float(described["mean"]),
    }


def _write_frame(frame: pd.DataFrame, path: Path) -> None:
    frame.to_csv(path, index=False)


def main() -> None:
    """Prepare the local cell-phone review files and write the report."""

    report = prepare_review_dataset()
    preparation = report["preparation"]
    print(f"Cleaned rows: {preparation['cleaned_rows']}")
    print(f"Labels: {preparation['sentiment_label_counts']}")
    print(f"Splits: {preparation['split_counts']}")


if __name__ == "__main__":
    main()
