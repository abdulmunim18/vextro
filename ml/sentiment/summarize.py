"""Product-level extractive and abstractive review summarization.

This is separate from sentiment classification. The prepared cell-phone
reviews have no human summaries, so nothing here is trained on summary
targets and ROUGE is not reported as accuracy against a gold summary.

Extractive summaries copy sentences from one product. Abstractive summaries
are generated only from those sentences by a pretrained BART-family model.
Positive points, negative points, and aspect complaints are counted from
the same product's text. A missing aspect or an unseen complaint stays empty.
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[1]
LOCAL_DEPS = ML_ROOT.parent / ".pydeps"
if LOCAL_DEPS.exists() and str(LOCAL_DEPS) not in sys.path:
    sys.path.insert(0, str(LOCAL_DEPS))

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

from sentiment.aspects import ASPECTS, evidence_clauses, split_aspect_clauses

PREPARED_REVIEWS = (
    ML_ROOT / "datasets" / "amazon_cell_phones" / "prepared" / "reviews_clean.csv"
)
ITEMS_PATH = ML_ROOT / "datasets" / "amazon_cell_phones" / "items.csv"
SUMMARY_DIR = ML_ROOT / "artifacts" / "sentiment_summary"

MODEL_NAME = "sshleifer/distilbart-cnn-12-6"
MODEL_REASON = (
    "DistilBART CNN is a distilled BART summarizer trained on CNN/DailyMail. "
    "bart-large-cnn is the larger BART summarizer. DistilBART is the one run "
    "here because this laptop GPU has 4 GB."
)
ENGLISH_SPLITS = ("train", "validation", "test")
LABELS = ("positive", "neutral", "negative")
MAX_EXTRACTIVE_SENTENCES = 4
MIN_SENTENCE_WORDS = 4
MIN_SUMMARY_WORDS = 7
MAX_SUMMARY_WORDS = 45
CONCENTRATION_RATIO = 1.25
TOP_K_NEIGHBORS = 10
SIMILARITY_THRESHOLD = 0.08
REDUNDANCY_THRESHOLD = 0.82
PAGERANK_DAMPING = 0.85
MIN_POINT_SUPPORT = 2
MAX_POINTS = 5
MIN_COMMON_SUPPORT = 2
MAX_COMPLAINT_GROUPS = 8
INPUT_TOKEN_LIMIT = 512
SAMPLE_FILTERS = {
    "midsize": (40, 250),
    "small": (20, 80),
    "short_min": 3,
}

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\s*;\s*|\n+|(?:===>)+")
TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:'[a-z]+)?", re.IGNORECASE)
WORD_PATTERN = re.compile(r"[A-Za-z0-9']+")
WHITESPACE = re.compile(r"\s+")
NEGATION_PREFIX = re.compile(
    r"\b(?:not|no|never|without|n't)\b\s*(?:\w+\s*){0,2}$",
    re.IGNORECASE,
)

POINT_STOP = set(ENGLISH_STOP_WORDS) | {
    "phone",
    "phones",
    "product",
    "amazon",
    "review",
    "reviews",
    "star",
    "stars",
    "one",
    "would",
    "really",
    "just",
    "like",
    "also",
    "get",
    "got",
    "even",
    "still",
    "much",
    "many",
    "time",
    "times",
    "far",
    "day",
    "days",
    "thing",
    "things",
    "lot",
    "bit",
    "good",
    "great",
    "nice",
    "best",
    "better",
    "excellent",
    "awesome",
    "perfect",
    "love",
    "loved",
    "bad",
    "poor",
    "terrible",
    "work",
    "works",
    "working",
    "use",
    "used",
    "using",
    "it's",
    "that's",
    "don't",
    "doesn't",
    "didn't",
    "can't",
    "i'm",
    "i've",
    "came",
    "come",
    "bought",
    "buy",
    "got",
}

_CUE_SPECS = (
    ("never arrived", r"\bnever arrived\b"),
    ("stopped working", r"\bstopped working\b"),
    ("does not work", r"\b(?:does not|doesn't|did not|didn't) work\b"),
    ("not working", r"\bnot working\b"),
    ("fell apart", r"\bfell apart\b"),
    ("wore out", r"\bwore out\b"),
    ("did not last", r"\b(?:did not|didn't) last\b"),
    ("broken", r"\bbroken\b"),
    ("broke", r"\bbroke\b"),
    ("cracked", r"\bcracked\b"),
    ("damaged", r"\bdamaged\b"),
    ("defective", r"\bdefective\b"),
    ("failed", r"\bfailed\b"),
    ("failure", r"\bfailure\b"),
    ("died", r"\bdied\b"),
    ("dead", r"\bdead\b"),
    ("terrible", r"\bterrible\b"),
    ("horrible", r"\bhorrible\b"),
    ("poor", r"\bpoor\b"),
    ("bad", r"\bbad\b"),
    ("worst", r"\bworst\b"),
    ("disappointed", r"\bdisappointed\b"),
    ("refund", r"\brefund\b"),
    ("delayed", r"\bdelayed\b"),
    ("delay", r"\bdelay\b"),
    ("late", r"\blate\b"),
    ("slow", r"\bslow\b"),
)
CUE_PATTERNS = tuple(
    (name, re.compile(pattern, re.IGNORECASE)) for name, pattern in _CUE_SPECS
)

ROUGE_NOTE = (
    "The cell-phone reviews have no human reference summaries. "
    "ROUGE-1, ROUGE-2, and ROUGE-L compare the abstractive output with two "
    "texts from the same product: the extractive sentences, and the evidence "
    "packet actually given to the generator. Neither score is accuracy against "
    "a gold summary. Words listed as absent are exact tokens in the generated "
    "summary that do not occur in this product's reviews. A paraphrase can "
    "appear there without being a new fact, and a matching word can still be "
    "used in a new claim."
)
OPINION_NOTE = (
    "The opinion counts are the star-rating weak labels already stored for "
    "this product. They are not a new sentiment classification and they do "
    "not name a feature."
)
COMPLAINT_NOTE = (
    "A complaint is a clause from this product that mentions quality, "
    "shipping, or durability and also contains a negative cue. The clause "
    "text is copied. Support is the number of this product's reviews that "
    "contain the same clause. Common means support is at least 2. No cue "
    "means the complaint list is empty."
)

REQUIRED_COLUMNS = ("product_id", "source_row", "model_text", "sentiment_label")
# Latin and Urdu marks that already end a sentence.
SENTENCE_END = (".", "!", "?", "…", "۔", "؟")


def _join_sentences(texts: Sequence[str]) -> str:
    """Keep quoted sentences apart: many Roman Urdu reviews have no full stop."""

    if len(texts) < 2:
        return " ".join(texts)
    return " ".join(
        text
        if text.rstrip("\"')]}»”’ ").endswith(SENTENCE_END)
        else f"{text.rstrip(' ,;:-')}."
        for text in texts
    )


def summarize_product(
    reviews: pd.DataFrame,
    abstractive: Callable[[str], str] | None = None,
    max_sentences: int = MAX_EXTRACTIVE_SENTENCES,
    min_support: int = MIN_POINT_SUPPORT,
) -> dict[str, object]:
    """Summarize one product from its own reviews."""

    frame = _one_product(reviews)
    product_id = str(frame["product_id"].iloc[0])
    sentences = _collect_sentences(frame)
    ranking_sentences = _sentences_for_summary(sentences)
    ranking, scores = _rank_sentences(ranking_sentences)
    selected = _select_sentences(ranking_sentences, scores, max_sentences)
    extractive = _join_sentences([sentence.text for sentence in selected])
    name_stops = _name_stops(frame)
    positives = _frequent_points(sentences, "positive", min_support, name_stops)
    negatives = _frequent_points(sentences, "negative", min_support, name_stops)
    complaint_rows = _complaint_rows(frame)
    complaints = _complaint_lists(complaint_rows)
    abstractive_input, omitted_inputs = _generation_input(
        extractive,
        positives,
        negatives,
        complaints,
    )
    source_text = "\n".join(
        text for text in frame["model_text"].fillna("").astype(str) if text.strip()
    )
    abstractive_summary = None
    if abstractive_input and abstractive is not None:
        abstractive_summary = WHITESPACE.sub(" ", abstractive(abstractive_input)).strip()
    compact_source = WHITESPACE.sub(" ", source_text)
    verbatim = all(sentence.text in compact_source for sentence in selected)
    score_by_sentence = {
        id(sentence): scores[index] for index, sentence in enumerate(ranking_sentences)
    }
    evaluation = {
        "gold_reference": None,
        "note": ROUGE_NOTE,
        "extractive_sentences_are_verbatim": verbatim,
        "extractive_rouge1_precision_against_source": (
            rouge_n(extractive, source_text, 1)["precision"] if extractive else None
        ),
        "rouge_against_extractive": (
            rouge_scores(abstractive_summary, extractive)
            if abstractive_summary and extractive
            else None
        ),
        "rouge_against_abstractive_input": (
            rouge_scores(abstractive_summary, abstractive_input)
            if abstractive_summary and abstractive_input
            else None
        ),
        "summary_words_absent_from_reviews": (
            unsupported_content_words(abstractive_summary, source_text)
            if abstractive_summary
            else []
        ),
    }
    return {
        "product_id": product_id,
        "brand": _mode(frame["brand"]) if "brand" in frame.columns else None,
        "product_title": (
            _mode(frame["product_title"]) if "product_title" in frame.columns else None
        ),
        "review_count": int(len(frame)),
        "sentence_count": len(sentences),
        "extractive_candidate_count": len(ranking_sentences),
        "general_opinion": _general_opinion(frame),
        "extractive_summary": extractive,
        "extractive_method": ranking,
        "extractive_evidence": [
            {
                "sentence": sentence.text,
                "source_row": sentence.source_row,
                "score": round(float(score_by_sentence[id(sentence)]), 6),
                "support": len(sentence.source_rows),
            }
            for sentence in selected
        ],
        "abstractive_summary": abstractive_summary,
        "abstractive_input": abstractive_input if abstractive is not None else None,
        "abstractive_input_omitted": omitted_inputs,
        "key_positive_points": [_point_line(point) for point in positives],
        "key_negative_points": [_point_line(point) for point in negatives],
        "positive_point_evidence": positives,
        "negative_point_evidence": negatives,
        "quality_complaints": complaints["quality"]["common"],
        "shipping_complaints": complaints["shipping"]["common"],
        "durability_complaints": complaints["durability"]["common"],
        "quality_complaint_mentions": complaints["quality"]["mentions"],
        "shipping_complaint_mentions": complaints["shipping"]["mentions"],
        "durability_complaint_mentions": complaints["durability"]["mentions"],
        "complaint_note": COMPLAINT_NOTE,
        "evaluation": evaluation,
    }


def summarize_products(
    reviews: pd.DataFrame,
    product_ids: Sequence[str],
    abstractive: Callable[[str], str] | None = None,
) -> list[dict[str, object]]:
    """Summarize each requested product from its own rows."""

    results = []
    identifiers = reviews["product_id"].astype(str)
    for product_id in product_ids:
        subset = reviews.loc[identifiers == str(product_id)].copy()
        if subset.empty:
            raise ValueError(f"No reviews for product {product_id}.")
        results.append(summarize_product(subset, abstractive=abstractive))
    return results


def select_sample_products(
    reviews: pd.DataFrame,
    midsize: tuple[int, int] = SAMPLE_FILTERS["midsize"],
    small: tuple[int, int] = SAMPLE_FILTERS["small"],
    short_min: int = SAMPLE_FILTERS["short_min"],
) -> list[dict[str, object]]:
    """Pick four evaluation products with disjoint ids and fixed tie breaks."""

    labels = reviews["sentiment_label"].astype(str)
    unexpected = sorted(set(labels) - set(LABELS))
    if unexpected:
        raise ValueError(f"Unexpected sentiment labels: {unexpected}.")
    product_ids = reviews["product_id"].astype(str)
    counts = product_ids.value_counts()
    negative_share = _label_share(product_ids, labels, "negative", counts)
    positive_share = _label_share(product_ids, labels, "positive", counts)
    chosen: set[str] = set()
    selected: list[dict[str, object]] = []

    def add(role: str, scores: pd.Series, reason: str) -> None:
        available = scores.drop(
            labels=[product_id for product_id in chosen if product_id in scores.index],
            errors="ignore",
        )
        if available.empty:
            return
        best = float(available.max())
        product_id = sorted(available[available == best].index.astype(str))[0]
        chosen.add(product_id)
        selected.append(
            {
                "role": role,
                "product_id": product_id,
                "review_count": int(counts.loc[product_id]),
                "reason": reason,
            }
        )

    add("most_reviews", counts.astype(float), "Most English reviews.")
    mid_ids = counts[(counts >= midsize[0]) & (counts <= midsize[1])].index
    add(
        "highest_negative_share",
        negative_share.loc[negative_share.index.intersection(mid_ids)],
        f"Highest share of 1-2 star labels among products with {midsize[0]} to {midsize[1]} English reviews.",
    )
    small_ids = counts[(counts >= small[0]) & (counts <= small[1])].index
    add(
        "highest_positive_share",
        positive_share.loc[positive_share.index.intersection(small_ids)],
        f"Highest share of 4-5 star labels among products with {small[0]} to {small[1]} English reviews.",
    )
    short_ids = counts[counts >= short_min].index
    add(
        "fewest_reviews",
        -counts.loc[short_ids].astype(float),
        f"Fewest English reviews among products that have at least {short_min}.",
    )
    return selected


def rouge_scores(candidate: str, reference: str) -> dict[str, dict[str, float]]:
    """Unstemmed ROUGE-1, ROUGE-2, and ROUGE-L precision, recall, and F1."""

    return {
        "rouge1": rouge_n(candidate, reference, 1),
        "rouge2": rouge_n(candidate, reference, 2),
        "rougeL": rouge_l(candidate, reference),
    }


def rouge_n(candidate: str, reference: str, n: int) -> dict[str, float]:
    candidate_counts = Counter(_ngrams(_tokens(candidate), n))
    reference_counts = Counter(_ngrams(_tokens(reference), n))
    overlap = sum((candidate_counts & reference_counts).values())
    return _prf(
        overlap,
        sum(candidate_counts.values()),
        sum(reference_counts.values()),
    )


def rouge_l(candidate: str, reference: str) -> dict[str, float]:
    candidate_tokens = _tokens(candidate)
    reference_tokens = _tokens(reference)
    return _prf(
        _lcs_length(candidate_tokens, reference_tokens),
        len(candidate_tokens),
        len(reference_tokens),
    )


def unsupported_content_words(summary: str, source: str) -> list[str]:
    """Return generated content tokens that do not occur in the source."""

    source_tokens = set(_tokens(source))
    missing: list[str] = []
    for token in _tokens(summary):
        if len(token) < 4 or token in ENGLISH_STOP_WORDS or token in source_tokens:
            continue
        if token not in missing:
            missing.append(token)
    return missing


def _summarizer_libraries():
    """Import the neural summarizer only when a summary is actually generated."""

    import torch
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    return torch, AutoTokenizer, AutoModelForSeq2SeqLM


def load_summarizer(
    model_name: str = MODEL_NAME,
    device: torch.device | None = None,
    *,
    local_files_only: bool = False,
) -> tuple[object, object, object, int]:
    """Load the pretrained summarizer. This does not fine-tune it."""

    torch, AutoTokenizer, AutoModelForSeq2SeqLM = _summarizer_libraries()
    selected = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer = AutoTokenizer.from_pretrained(model_name, local_files_only=local_files_only)
    model = AutoModelForSeq2SeqLM.from_pretrained(model_name, local_files_only=local_files_only)
    model.to(selected)
    model.eval()
    parameters = sum(parameter.numel() for parameter in model.parameters())
    return tokenizer, model, selected, parameters


def generate_summary(
    text: str,
    tokenizer: AutoTokenizer,
    model: torch.nn.Module,
    device: torch.device,
    num_beams: int = 4,
) -> tuple[str, dict[str, object]]:
    """Summarize text already limited to one product's extractive sentences."""

    if not text or not str(text).strip():
        raise ValueError("Abstractive input is empty.")
    torch, _tokenizer_cls, _model_cls = _summarizer_libraries()
    encoded = tokenizer(
        str(text),
        truncation=True,
        max_length=INPUT_TOKEN_LIMIT,
        return_tensors="pt",
    )
    input_tokens = int(encoded["input_ids"].shape[1])
    raw_tokens = int(
        tokenizer(str(text), truncation=False, return_tensors="pt")["input_ids"].shape[1]
    )
    max_length = min(80, max(8, int(input_tokens * 0.55)))
    min_length = max(1, min(8, max_length // 3))
    if min_length >= max_length:
        min_length = max(1, max_length - 1)
    repeat_block = 3 if max_length >= 20 else 0
    inputs = {
        "input_ids": encoded["input_ids"].to(device),
        "attention_mask": encoded["attention_mask"].to(device),
    }
    used_beams = num_beams
    half_precision = False
    try:
        output_ids = _generate_ids(
            model,
            inputs,
            device,
            max_length,
            min_length,
            used_beams,
            repeat_block,
        )
    except RuntimeError as error:
        if device.type != "cuda" or "out of memory" not in str(error).lower():
            raise
        torch.cuda.empty_cache()
        model.half()
        half_precision = True
        used_beams = 1
        output_ids = _generate_ids(
            model,
            inputs,
            device,
            max_length,
            min_length,
            used_beams,
            repeat_block,
        )
    summary = tokenizer.decode(output_ids, skip_special_tokens=True)
    summary = WHITESPACE.sub(" ", summary).strip()
    meta = {
        "model_name": MODEL_NAME,
        "device": device.type,
        "input_tokens": input_tokens,
        "input_truncated": raw_tokens > INPUT_TOKEN_LIMIT,
        "max_length": max_length,
        "min_length": min_length,
        "num_beams": used_beams,
        "length_penalty": 1.0,
        "no_repeat_ngram_size": repeat_block,
        "half_precision": half_precision,
    }
    return summary, meta


def run_summary_sample() -> dict[str, object]:
    """Summarize four products chosen from the prepared English reviews."""

    started = time.perf_counter()
    reviews = _load_english_reviews()
    sample = select_sample_products(reviews)
    titles = _load_titles()
    if titles is not None:
        reviews = reviews.merge(titles, on="product_id", how="left")
    tokenizer, model, device, parameters = load_summarizer()
    print(
        f"summarizer {MODEL_NAME} device {device.type} parameters {parameters}",
        flush=True,
    )
    products: list[dict[str, object]] = []
    for choice in sample:
        product_started = time.perf_counter()
        print(
            f"start {choice['role']} {choice['product_id']} reviews {choice['review_count']}",
            flush=True,
        )
        subset = reviews.loc[
            reviews["product_id"].astype(str) == str(choice["product_id"])
        ].copy()
        generation_meta: dict[str, object] = {}

        def abstractive(text: str, box: dict[str, object] = generation_meta) -> str:
            summary, meta = generate_summary(text, tokenizer, model, device)
            box.clear()
            box.update(meta)
            return summary

        result = summarize_product(subset, abstractive=abstractive)
        result["sample_role"] = choice["role"]
        result["sample_reason"] = choice["reason"]
        result["abstractive_model"] = generation_meta
        result["elapsed_seconds"] = round(time.perf_counter() - product_started, 3)
        products.append(result)
        print(
            f"{choice['role']} {choice['product_id']} reviews {choice['review_count']} "
            f"seconds {result['elapsed_seconds']}",
            flush=True,
        )
        _write_json(
            SUMMARY_DIR / "sample_summaries.json",
            {"complete": False, "products": products},
        )
    evaluation = _aggregate_evaluation(products)
    payload = {
        "complete": True,
        "dataset": "Amazon Cell Phones Reviews, prepared English splits",
        "product_id_note": (
            "product_id is the Amazon ASIN in the prepared review file. "
            "A numeric id such as 101 is not an id in this file."
        ),
        "model_name": MODEL_NAME,
        "model_reason": MODEL_REASON,
        "parameters": parameters,
        "device": device.type,
        "trained_for_this_task": False,
        "gold_summaries": None,
        "sample": sample,
        "products": products,
        "evaluation": evaluation,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    SUMMARY_DIR.mkdir(parents=True, exist_ok=True)
    _write_json(SUMMARY_DIR / "sample_summaries.json", payload)
    _write_json(SUMMARY_DIR / "evaluation.json", evaluation)
    print(f"saved {SUMMARY_DIR}", flush=True)
    return payload


def _generate_ids(
    model: torch.nn.Module,
    inputs: Mapping[str, torch.Tensor],
    device: torch.device,
    max_length: int,
    min_length: int,
    num_beams: int,
    repeat_block: int,
) -> torch.Tensor:
    torch, _tokenizer_cls, _model_cls = _summarizer_libraries()
    use_cuda = device.type == "cuda"
    with torch.inference_mode():
        with torch.autocast(
            device_type="cuda",
            dtype=torch.float16,
            enabled=use_cuda and not _model_is_half(model),
        ):
            output = model.generate(
                **inputs,
                num_beams=num_beams,
                max_length=max_length,
                min_length=min_length,
                length_penalty=1.0,
                no_repeat_ngram_size=repeat_block,
                early_stopping=True,
                do_sample=False,
            )
    return output[0].detach().cpu()


def _model_is_half(model: torch.nn.Module) -> bool:
    return next(model.parameters()).dtype == torch.float16


def _load_english_reviews() -> pd.DataFrame:
    columns = [
        "source_row",
        "product_id",
        "brand",
        "rating",
        "model_text",
        "sentiment_label",
        "split",
    ]
    frame = pd.read_csv(PREPARED_REVIEWS, usecols=columns)
    english = frame.loc[frame["split"].isin(ENGLISH_SPLITS)].copy()
    english["product_id"] = english["product_id"].astype(str)
    return english.drop(columns=["split"])


def _load_titles() -> pd.DataFrame | None:
    if not ITEMS_PATH.exists():
        return None
    items = pd.read_csv(ITEMS_PATH, usecols=["asin", "title"])
    items = items.rename(columns={"asin": "product_id", "title": "product_title"})
    items["product_id"] = items["product_id"].astype(str)
    items = items.drop_duplicates(subset=["product_id"], keep="first")
    return items


def _aggregate_evaluation(products: Sequence[Mapping[str, object]]) -> dict[str, object]:
    extractive_scores = [
        product["evaluation"]["rouge_against_extractive"]
        for product in products
        if product["evaluation"]["rouge_against_extractive"] is not None
    ]
    input_scores = [
        product["evaluation"]["rouge_against_abstractive_input"]
        for product in products
        if product["evaluation"]["rouge_against_abstractive_input"] is not None
    ]
    return {
        "gold_reference": None,
        "note": ROUGE_NOTE,
        "product_count": len(products),
        "mean_rouge_against_extractive": _mean_rouge(extractive_scores),
        "mean_rouge_against_abstractive_input": _mean_rouge(input_scores),
        "products": [
            {
                "product_id": product["product_id"],
                "sample_role": product.get("sample_role"),
                "rouge_against_extractive": product["evaluation"][
                    "rouge_against_extractive"
                ],
                "rouge_against_abstractive_input": product["evaluation"][
                    "rouge_against_abstractive_input"
                ],
                "extractive_rouge1_precision_against_source": product["evaluation"][
                    "extractive_rouge1_precision_against_source"
                ],
                "summary_words_absent_from_reviews": product["evaluation"][
                    "summary_words_absent_from_reviews"
                ],
                "extractive_sentences_are_verbatim": product["evaluation"][
                    "extractive_sentences_are_verbatim"
                ],
            }
            for product in products
        ],
    }


def _mean_rouge(
    scores: Sequence[Mapping[str, Mapping[str, float]]],
) -> dict[str, dict[str, float]] | None:
    if not scores:
        return None
    averaged: dict[str, dict[str, float]] = {}
    for metric in ("rouge1", "rouge2", "rougeL"):
        averaged[metric] = {}
        for field in ("precision", "recall", "f1"):
            values = [float(score[metric][field]) for score in scores]
            averaged[metric][field] = round(sum(values) / len(values), 6)
    return averaged


def _one_product(reviews: pd.DataFrame) -> pd.DataFrame:
    missing = [column for column in REQUIRED_COLUMNS if column not in reviews.columns]
    if missing:
        raise ValueError(f"Missing review columns: {missing}.")
    if reviews.empty:
        raise ValueError("Product review frame is empty.")
    identifiers = reviews["product_id"].astype(str).unique().tolist()
    if len(identifiers) != 1:
        raise ValueError("Summaries are limited to one product_id per call.")
    labels = set(reviews["sentiment_label"].astype(str))
    unexpected = sorted(labels - set(LABELS))
    if unexpected:
        raise ValueError(f"Unexpected sentiment labels: {unexpected}.")
    frame = reviews.sort_values(["source_row"], kind="mergesort").reset_index(drop=True)
    frame["product_id"] = frame["product_id"].astype(str)
    return frame


def _general_opinion(frame: pd.DataFrame) -> dict[str, object]:
    labels = frame["sentiment_label"].astype(str)
    counts = {label: int((labels == label).sum()) for label in LABELS}
    leaders = [
        label for label, count in counts.items() if count == max(counts.values())
    ]
    majority = leaders[0] if len(leaders) == 1 else "tie"
    total = int(len(frame))
    text = (
        f"Of {total} English reviews, "
        f"{_review_count_clause(counts['positive'], 'has a 4 or 5 star rating', 'have a 4 or 5 star rating')}, "
        f"{_review_count_clause(counts['neutral'], 'has 3 stars', 'have 3 stars')}, and "
        f"{_review_count_clause(counts['negative'], 'has a 1 or 2 star rating', 'have a 1 or 2 star rating')}."
    )
    opinion: dict[str, object] = {
        "text": text,
        "majority_rating_label": majority,
        "counts": counts,
        "note": OPINION_NOTE,
    }
    if "rating" in frame.columns:
        ratings = pd.to_numeric(frame["rating"], errors="coerce").dropna()
        if not ratings.empty:
            opinion["mean_rating"] = round(float(ratings.mean()), 4)
            opinion["rating_counts"] = {
                str(int(value)): int((ratings == value).sum())
                for value in range(1, 6)
                if int((ratings == value).sum())
            }
    return opinion


class _Sentence:
    def __init__(
        self,
        text: str,
        source_row: int,
        order: int,
        source_rows: tuple[int, ...],
        rows_by_label: dict[int, str],
    ) -> None:
        self.text = text
        self.source_row = source_row
        self.order = order
        self.source_rows = source_rows
        self.rows_by_label = rows_by_label

    def __repr__(self) -> str:
        return f"_Sentence({self.source_row}, {self.text!r})"


def _collect_sentences(frame: pd.DataFrame) -> list[_Sentence]:
    grouped: dict[str, dict[str, object]] = {}
    order = 0
    for row in frame.itertuples(index=False):
        text = "" if pd.isna(row.model_text) else str(row.model_text)
        label = str(row.sentiment_label)
        source_row = int(row.source_row)
        for sentence in _split_sentences(text):
            key = WHITESPACE.sub(" ", sentence).casefold()
            existing = grouped.get(key)
            if existing is None:
                grouped[key] = {
                    "text": sentence,
                    "source_row": source_row,
                    "order": order,
                    "source_rows": [source_row],
                    "rows_by_label": {source_row: label},
                }
                order += 1
                continue
            rows = existing["source_rows"]
            labels = existing["rows_by_label"]
            if isinstance(rows, list) and source_row not in rows:
                rows.append(source_row)
            if isinstance(labels, dict):
                labels[source_row] = label
    sentences = [
        _Sentence(
            text=str(item["text"]),
            source_row=int(item["source_row"]),
            order=int(item["order"]),
            source_rows=tuple(int(value) for value in item["source_rows"]),
            rows_by_label={
                int(row_id): str(row_label)
                for row_id, row_label in item["rows_by_label"].items()
            },
        )
        for item in grouped.values()
    ]
    sentences.sort(key=lambda sentence: sentence.order)
    return _usable_sentences(sentences)


def _usable_sentences(sentences: list[_Sentence]) -> list[_Sentence]:
    long_enough = [
        sentence
        for sentence in sentences
        if _word_count(sentence.text) >= MIN_SENTENCE_WORDS
    ]
    if long_enough:
        return long_enough
    return [sentence for sentence in sentences if _word_count(sentence.text) >= 1]


def _split_sentences(text: str) -> list[str]:
    parts = []
    for part in SENTENCE_SPLIT.split(text):
        sentence = WHITESPACE.sub(" ", part).strip(" \"'")
        if sentence:
            parts.append(sentence)
    return parts


def _rank_sentences(sentences: list[_Sentence]) -> tuple[str, list[float]]:
    count = len(sentences)
    if count == 0:
        return "none", []
    if count == 1:
        return "single_sentence", [1.0]
    try:
        matrix = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 1),
            min_df=1,
        ).fit_transform(sentence.text for sentence in sentences)
    except ValueError:
        return "equal_no_vocabulary", [1.0 / count] * count
    edges = _similarity_edges(matrix)
    if edges.nnz == 0:
        return "tfidf_centroid", _centroid_scores(matrix).tolist()
    return "textrank_tfidf_cosine", _pagerank(edges).tolist()


def _similarity_edges(matrix: sparse.spmatrix) -> sparse.csr_matrix:
    count = matrix.shape[0]
    neighbors = min(TOP_K_NEIGHBORS, count - 1)
    rows: list[int] = []
    columns: list[int] = []
    weights: list[float] = []
    block_size = 128
    for start in range(0, count, block_size):
        end = min(start + block_size, count)
        similarity = (matrix[start:end] @ matrix.T).toarray()
        for local, row in enumerate(similarity):
            index = start + local
            row[index] = 0.0
            candidates = np.argpartition(row, -neighbors)[-neighbors:]
            for other in candidates:
                weight = float(row[int(other)])
                if weight >= SIMILARITY_THRESHOLD:
                    rows.append(index)
                    columns.append(int(other))
                    weights.append(weight)
    if not rows:
        return sparse.csr_matrix((count, count), dtype=float)
    directed = sparse.coo_matrix(
        (weights, (rows, columns)),
        shape=(count, count),
        dtype=float,
    ).tocsr()
    return directed.maximum(directed.T)


def _pagerank(adjacency: sparse.csr_matrix) -> np.ndarray:
    count = adjacency.shape[0]
    outgoing = np.asarray(adjacency.sum(axis=1)).ravel()
    inverse = np.zeros(count, dtype=float)
    linked = outgoing > 0
    inverse[linked] = 1.0 / outgoing[linked]
    scores = np.full(count, 1.0 / count)
    teleport = (1.0 - PAGERANK_DAMPING) / count
    for _ in range(80):
        distributed = scores * inverse
        updated = PAGERANK_DAMPING * np.asarray(adjacency.T @ distributed).ravel()
        updated += teleport
        updated += PAGERANK_DAMPING * float(scores[~linked].sum()) / count
        if np.allclose(updated, scores, atol=1e-8):
            return updated
        scores = updated
    return scores


def _centroid_scores(matrix: sparse.spmatrix) -> np.ndarray:
    centroid = np.asarray(matrix.mean(axis=0)).ravel()
    norm = float(np.linalg.norm(centroid))
    if norm == 0.0:
        return np.ones(matrix.shape[0], dtype=float)
    return np.asarray(matrix @ (centroid / norm)).ravel()


def _select_sentences(
    sentences: list[_Sentence],
    scores: Sequence[float],
    max_sentences: int,
) -> list[_Sentence]:
    if not sentences:
        return []
    ranked = sorted(
        range(len(sentences)),
        key=lambda index: (-float(scores[index]), sentences[index].order),
    )
    vectors = _sentence_vectors([sentence.text for sentence in sentences])
    selected: list[int] = []
    for index in ranked:
        if len(selected) >= max_sentences:
            break
        if any(_cosine(vectors, index, previous) > REDUNDANCY_THRESHOLD for previous in selected):
            continue
        selected.append(index)
    selected.sort(key=lambda index: sentences[index].order)
    return [sentences[index] for index in selected]


def _sentence_vectors(texts: Sequence[str]) -> sparse.csr_matrix | None:
    try:
        return TfidfVectorizer(stop_words="english").fit_transform(texts).tocsr()
    except ValueError:
        return None


def _cosine(
    vectors: sparse.csr_matrix | None,
    left: int,
    right: int,
) -> float:
    if vectors is None:
        return 0.0
    return float(vectors[left].multiply(vectors[right]).sum())


def _sentences_for_summary(sentences: Sequence[_Sentence]) -> list[_Sentence]:
    """Rank sentences long enough to carry a review point.

    Very short lines such as "Do not buy this." match many reviews and can
    crowd out the sentences that state the actual point. When at least two
    sentences fall between 7 and 45 words, only those are ranked.
    """

    preferred = [
        sentence
        for sentence in sentences
        if MIN_SUMMARY_WORDS <= _word_count(sentence.text) <= MAX_SUMMARY_WORDS
    ]
    if len(preferred) >= 2:
        return preferred
    return list(sentences)


def _review_texts_for_label(
    sentences: Sequence[_Sentence],
    label: str,
) -> tuple[list[_Sentence], list[str]]:
    labeled = [
        sentence
        for sentence in sentences
        if any(row_label == label for row_label in sentence.rows_by_label.values())
    ]
    grouped: dict[int, list[str]] = {}
    for sentence in labeled:
        for source_row, row_label in sentence.rows_by_label.items():
            if row_label != label:
                continue
            grouped.setdefault(source_row, []).append(sentence.text)
    return labeled, ["\n".join(parts) for parts in grouped.values()]


def _frequent_points(
    sentences: Sequence[_Sentence],
    label: str,
    min_support: int,
    extra_stops: set[str] | None = None,
) -> list[dict[str, object]]:
    labeled, review_texts = _review_texts_for_label(sentences, label)
    if len(review_texts) < min_support:
        return []
    other_label = "negative" if label == "positive" else "positive"
    _, other_texts = _review_texts_for_label(sentences, other_label)
    try:
        vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),
            min_df=1,
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z']+\b",
        )
        matrix = vectorizer.fit_transform(sentence.text for sentence in labeled)
    except ValueError:
        return []
    totals = np.asarray(matrix.sum(axis=0)).ravel()
    vocabulary = vectorizer.vocabulary_
    analyzer = vectorizer.build_analyzer()
    support_counts: Counter[str] = Counter()
    for review in review_texts:
        support_counts.update(set(analyzer(review)))
    ranked_terms = []
    for term, analyzer_support in support_counts.items():
        if analyzer_support < min_support or not _keep_term(term, extra_stops):
            continue
        exact_support = _phrase_support(review_texts, term)
        if exact_support < min_support or term not in vocabulary:
            continue
        if not _concentrated(exact_support, len(review_texts), other_texts, term):
            continue
        ranked_terms.append((exact_support, float(totals[vocabulary[term]]), term))
    ranked_terms.sort(key=lambda item: (-item[0], -len(item[2].split()), -item[1], item[2]))
    points: list[dict[str, object]] = []
    used_sentences: set[str] = set()
    for support, _total, term in ranked_terms:
        if _dominated_unigram(term, support, ranked_terms, min_support):
            continue
        candidates = [
            sentence
            for sentence in labeled
            if sentence.text not in used_sentences and _contains_phrase(sentence.text, term)
        ]
        if not candidates:
            candidates = [
                sentence for sentence in labeled if _contains_phrase(sentence.text, term)
            ]
        example = _example_sentence(candidates, label)
        if example is None:
            continue
        used_sentences.add(example.text)
        matching_rows = [
            row_id
            for row_id, row_label in example.rows_by_label.items()
            if row_label == label
        ]
        points.append(
            {
                "term": term,
                "review_count": int(support),
                "sentence": example.text,
                "source_row": min(matching_rows),
            }
        )
        if len(points) >= MAX_POINTS:
            break
    return points


def _keep_term(term: str, extra_stops: set[str] | None = None) -> bool:
    blocked = POINT_STOP if extra_stops is None else POINT_STOP | extra_stops
    parts = term.split()
    if any(part in blocked or len(part) < 3 for part in parts):
        return False
    return True


def _concentrated(
    support: int,
    review_count: int,
    other_reviews: Sequence[str],
    term: str,
) -> bool:
    """Keep a term when it is more common in this rating group than the other."""

    if len(other_reviews) < 2 or review_count == 0:
        return True
    other_support = _phrase_support(other_reviews, term)
    target_rate = support / review_count
    other_rate = other_support / len(other_reviews)
    return target_rate >= other_rate * CONCENTRATION_RATIO


def _dominated_unigram(
    term: str,
    support: int,
    ranked_terms: Sequence[tuple[int, float, str]],
    min_support: int,
) -> bool:
    if " " in term:
        return False
    for other_support, _total, other in ranked_terms:
        parts = other.split()
        if (
            len(parts) == 2
            and term in parts
            and other_support >= min_support
            and other_support >= 0.5 * support
        ):
            return True
    return False


def _name_stops(frame: pd.DataFrame) -> set[str]:
    if "brand" not in frame.columns:
        return set()
    brand = _mode(frame["brand"])
    if brand is None:
        return set()
    return {
        token.casefold()
        for token in WORD_PATTERN.findall(brand)
        if len(token) >= 3
    }


def _phrase_support(reviews: Sequence[str], term: str) -> int:
    pattern = re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE)
    return sum(1 for review in reviews if pattern.search(review))


def _contains_phrase(text: str, term: str) -> bool:
    return re.search(rf"\b{re.escape(term)}\b", text, re.IGNORECASE) is not None


def _example_sentence(
    candidates: Sequence[_Sentence],
    label: str,
) -> _Sentence | None:
    if not candidates:
        return None
    if label == "positive":
        without_cues = [
            sentence for sentence in candidates if not _negative_cues(sentence.text)
        ]
        if not without_cues:
            return None
        pool = without_cues
    elif label == "negative":
        with_cues = [
            sentence for sentence in candidates if _negative_cues(sentence.text)
        ]
        pool = with_cues or list(candidates)
    else:
        pool = list(candidates)
    readable = [
        sentence for sentence in pool if MIN_SUMMARY_WORDS <= _word_count(sentence.text) <= 40
    ]
    pool = readable or pool
    return sorted(
        pool,
        key=lambda sentence: (abs(_word_count(sentence.text) - 16), sentence.order),
    )[0]


def _generation_input(
    extractive: str,
    positives: Sequence[Mapping[str, object]],
    negatives: Sequence[Mapping[str, object]],
    complaints: Mapping[str, Mapping[str, Sequence[Mapping[str, object]]]],
    word_budget: int = 420,
) -> tuple[str, list[str]]:
    """Join verbatim evidence from one product, then stop at the word budget.

    The generator reads this packet and no other product. Repeated complaint
    clauses are added after the extractive sentences when those sentences do
    not already contain them.
    """

    pieces: list[str] = []

    def add(text: str) -> None:
        cleaned = WHITESPACE.sub(" ", text).strip()
        if not cleaned:
            return
        folded = cleaned.casefold()
        if any(
            folded in existing.casefold() or existing.casefold() in folded
            for existing in pieces
        ):
            return
        pieces.append(cleaned)

    if extractive:
        add(extractive)
    for point in list(positives)[:2] + list(negatives)[:2]:
        add(str(point["sentence"]))
    for aspect in ASPECTS:
        groups = list(complaints[aspect]["common"][:2]) or list(
            complaints[aspect]["mentions"][:1]
        )
        for item in groups:
            add(str(item["text"]))
    kept: list[str] = []
    words = 0
    for piece in pieces:
        piece_words = _word_count(piece)
        if kept and words + piece_words > word_budget:
            break
        kept.append(piece)
        words += piece_words
    return " ".join(kept), pieces[len(kept) :]


def _point_line(point: Mapping[str, object]) -> str:
    return f"{point['term']} ({point['review_count']} reviews): {point['sentence']}"


def _complaint_rows(frame: pd.DataFrame) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    for row in frame.itertuples(index=False):
        text = "" if pd.isna(row.model_text) else str(row.model_text)
        source_row = int(row.source_row)
        for sentence in _split_sentences(text):
            clauses = split_aspect_clauses(sentence)
            for aspect in ASPECTS:
                for clause in evidence_clauses(aspect, clauses):
                    cues = _negative_cues(clause)
                    if not cues or _word_count(clause) < 2:
                        continue
                    if clause not in sentence:
                        continue
                    found.append(
                        {
                            "aspect": aspect,
                            "text": clause,
                            "source_row": source_row,
                            "cues": cues,
                        }
                    )
    return found


def _negative_cues(clause: str) -> list[str]:
    cues: list[str] = []
    for name, pattern in CUE_PATTERNS:
        match = pattern.search(clause)
        if match is None:
            continue
        prefix = clause[max(0, match.start() - 32) : match.start()]
        if NEGATION_PREFIX.search(prefix):
            continue
        if name == "slow" and re.match(r"\s+motion\b", clause[match.end() :], re.IGNORECASE):
            continue
        cues.append(name)
    return cues


def _complaint_lists(
    rows: Sequence[Mapping[str, object]],
) -> dict[str, dict[str, list[dict[str, object]]]]:
    grouped: dict[str, dict[str, dict[str, object]]] = {aspect: {} for aspect in ASPECTS}
    for row in rows:
        aspect = str(row["aspect"])
        text = str(row["text"])
        key = re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()
        bucket = grouped[aspect].get(key)
        if bucket is None:
            grouped[aspect][key] = {
                "text": text,
                "source_rows": [int(row["source_row"])],
                "cues": list(row["cues"]),
            }
            continue
        source_row = int(row["source_row"])
        if source_row not in bucket["source_rows"]:
            bucket["source_rows"].append(source_row)
        for cue in row["cues"]:
            if cue not in bucket["cues"]:
                bucket["cues"].append(cue)
    lists: dict[str, dict[str, list[dict[str, object]]]] = {}
    for aspect in ASPECTS:
        mentions = []
        for bucket in grouped[aspect].values():
            source_rows = sorted(int(value) for value in bucket["source_rows"])
            mentions.append(
                {
                    "text": bucket["text"],
                    "support": len(source_rows),
                    "common": len(source_rows) >= MIN_COMMON_SUPPORT,
                    "source_rows": source_rows[:15],
                    "cues": bucket["cues"],
                }
            )
        mentions.sort(key=lambda item: (-int(item["support"]), str(item["text"])))
        lists[aspect] = {
            "mentions": mentions[:MAX_COMPLAINT_GROUPS],
            "common": [item for item in mentions if item["common"]][:MAX_COMPLAINT_GROUPS],
        }
    return lists


def _label_share(
    product_ids: pd.Series,
    labels: pd.Series,
    label: str,
    counts: pd.Series,
) -> pd.Series:
    hits = product_ids.loc[labels == label].value_counts()
    share = hits.reindex(counts.index, fill_value=0).astype(float)
    return share / counts.astype(float)


def _review_count_clause(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


def _mode(values: pd.Series) -> str | None:
    cleaned = values.dropna().astype(str).str.strip()
    cleaned = cleaned[cleaned != ""]
    if cleaned.empty:
        return None
    modes = sorted(cleaned.mode().astype(str).tolist())
    return modes[0] if modes else None


def _tokens(text: str) -> list[str]:
    return [token.casefold() for token in TOKEN_PATTERN.findall(text)]


def _ngrams(tokens: Sequence[str], n: int) -> list[tuple[str, ...]]:
    if n <= 0 or len(tokens) < n:
        return []
    return [tuple(tokens[index : index + n]) for index in range(len(tokens) - n + 1)]


def _lcs_length(left: Sequence[str], right: Sequence[str]) -> int:
    previous = [0] * (len(right) + 1)
    for token in left:
        current = [0]
        for index, other in enumerate(right, start=1):
            if token == other:
                current.append(previous[index - 1] + 1)
            else:
                current.append(max(current[-1], previous[index]))
        previous = current
    return previous[-1]


def _prf(overlap: int, candidate_count: int, reference_count: int) -> dict[str, float]:
    precision = overlap / candidate_count if candidate_count else 0.0
    recall = overlap / reference_count if reference_count else 0.0
    f1 = (
        2.0 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
    }


def _word_count(text: str) -> int:
    return len(WORD_PATTERN.findall(text))


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def main() -> None:
    run_summary_sample()


if __name__ == "__main__":
    main()
