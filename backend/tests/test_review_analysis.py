import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.review_analysis import ReviewAnalysis
from app.core.config import settings
from app.services.review_analysis_service import ReviewAnalysisService
from app.services.review_risk_engine import VERSION, analyze_review, normalize_comparison_text, text_similarity
from tests.test_reviews import TEST_INGESTION_KEY, authenticated_headers, create_review_listing, ingestion_headers


FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "review_risk_scenarios.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def configure_review_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ingestion_api_key", TEST_INGESTION_KEY)


def evidence(identifier: int, text: str | None, *, rating: int = 5, at: datetime | None = None, reviewer: str | None = None, verified: bool | None = None):
    return SimpleNamespace(id=identifier, review_text=text, rating=rating, reviewed_at=at, reviewer_external_id=reviewer, verified_purchase=verified, product_listing_id=100)


def test_similarity_normalizes_unicode_case_and_spacing_without_changing_source() -> None:
    source = " ＥxCeLlEnT  phone\u00a0Battery timing is very good. "
    assert normalize_comparison_text(source) == "excellent phone battery timing is very good."
    assert text_similarity(FIXTURES["near_duplicate"][0], FIXTURES["near_duplicate"][1]) >= 0.85
    assert text_similarity(FIXTURES["normal"][0], FIXTURES["normal"][1]) < 0.75
    assert text_similarity("Good", "good") == 0


def test_exact_duplicate_across_distinct_reviews_and_verified_reduction() -> None:
    text = "Excellent product highly recommended for the battery life."
    plain = evidence(1, text)
    verified = evidence(2, "  EXCELLENT  product highly recommended for the battery life. ", verified=True)
    first = analyze_review(plain, [plain, verified])
    second = analyze_review(verified, [plain, verified])
    assert first["is_exact_duplicate"] is True
    assert first["suspicion_score"] == 40
    assert second["suspicion_score"] == 30
    assert second["signals"]["applied_weights"]["verified_purchase"] == -10


def test_rating_text_conflict_and_negation_guard() -> None:
    mismatch = evidence(1, FIXTURES["mismatch"][0], rating=1)
    result = analyze_review(mismatch, [mismatch])
    assert result["rating_anomaly_score"] == 15
    assert result["suspicion_level"] == "low"
    negated = evidence(2, "Not excellent and never perfect in actual daily use.", rating=1)
    assert analyze_review(negated, [negated])["rating_anomaly_score"] == 0


def test_false_positive_guards_and_missing_optional_fields() -> None:
    short = evidence(1, "Good", rating=5)
    assert analyze_review(short, [short])["suspicion_score"] == 3
    normal = evidence(2, FIXTURES["normal"][0], rating=5)
    assert analyze_review(normal, [normal])["suspicion_score"] == 0
    no_text = evidence(3, None, rating=5)
    assert analyze_review(no_text, [no_text])["suspicion_score"] == 0
    at = datetime(2026, 3, 1, tzinfo=timezone.utc)
    same_day = [evidence(index, value, at=at + timedelta(hours=index)) for index, value in enumerate(FIXTURES["normal"], 1)]
    # Different wording on one day is not a similarity burst. From five reviews
    # it is a weak same-day signal (v2), which alone never leaves "low".
    results = [analyze_review(review, same_day) for review in same_day]
    assert all("similar_review_burst" not in result["signals"]["applied_weights"] for result in results)
    expected_day_signal = 10 if len(same_day) >= 5 else 0
    assert all(result["temporal_anomaly_score"] == expected_day_signal for result in results)
    assert all(result["suspicion_level"] == "low" for result in results)


def test_similarity_burst_and_reviewer_id_need_real_evidence() -> None:
    at = datetime(2026, 3, 1, tzinfo=timezone.utc)
    peers = [evidence(index, text, at=at + timedelta(hours=index), reviewer="same-id") for index, text in enumerate(FIXTURES["near_duplicate"], 1)]
    result = analyze_review(peers[0], peers)
    assert result["temporal_anomaly_score"] == 15
    assert result["reviewer_anomaly_score"] == 10
    assert result["suspicion_level"] in ("medium", "high")
    anonymous = [evidence(index, text, at=at + timedelta(hours=index)) for index, text in enumerate(FIXTURES["near_duplicate"], 1)]
    assert analyze_review(anonymous[0], anonymous)["reviewer_anomaly_score"] == 0


def test_combined_evidence_reaches_high_without_fraud_claim() -> None:
    at = datetime(2026, 3, 1, tzinfo=timezone.utc)
    text = "Excellent product absolutely perfect for my daily use."
    peers = [
        evidence(index, text, rating=1, at=at + timedelta(hours=index), reviewer="marketplace-buyer-7")
        for index in range(3)
    ]
    result = analyze_review(peers[0], peers)
    assert result["suspicion_score"] == 80
    assert result["suspicion_level"] == "high"
    assert result["is_exact_duplicate"] is True
    assert result["temporal_anomaly_score"] == 15
    assert result["reviewer_anomaly_score"] == 10
    assert all("fake" not in reason.casefold() for reason in result["reasons"])


def test_database_ingestion_persistence_idempotency_and_aggregate_api(client: TestClient, database_session: Session) -> None:
    product, listing, _seller = create_review_listing(database_session, platform_code="priceoye")
    at = datetime(2026, 3, 1, tzinfo=timezone.utc)
    texts = FIXTURES["near_duplicate"] + FIXTURES["mismatch"] + FIXTURES["normal"]
    payload = {
        "platform_code": "priceoye", "external_listing_id": listing.external_id,
        "source_url": "https://priceoye.pk/test-review-listing",
        "reviews": [
            {
                "external_review_id": f"risk-{index}-{listing.id}",
                "rating": (1 if index == 3 else 5 if index == 4 else 4),
                "review_text": text,
                "reviewed_at": (at + timedelta(hours=index)).isoformat(),
                "verified_purchase": True if index == 5 else None,
            }
            for index, text in enumerate(texts)
        ],
    }
    post = client.post("/api/v1/internal/acquisition/reviews", headers=ingestion_headers(), json=payload)
    assert post.status_code == 200, post.text
    assert post.json()["created_count"] == 10
    auth = authenticated_headers(client)
    summary_url = f"/api/v1/products/{product.id}/review-analysis"
    # review-analysis GET is now public; only rerun is authenticated.
    assert client.get(summary_url).status_code == 200
    first = client.get(summary_url, headers=auth, params={"listing_id": listing.id})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["analysis_version"] == VERSION
    assert body["total_reviews"] == body["analyzed_reviews"] == 10
    assert (body["low"], body["medium"], body["high"]) == (7, 3, 0)
    assert body["near_duplicate_count"] == 3
    # 15.0 from the v1 rules plus the v2 same-day signal: all ten reviews share a
    # date, so nine get +10 (the verified review stays clamped at 0).
    assert body["average_suspicion_score"] == 24.0
    assert sum(item["rating_anomaly_score"] == 15 for item in body["reviews"]) == 2
    assert all(0 <= item["suspicion_score"] <= 100 for item in body["reviews"])
    assert all(item["reasons"] for item in body["reviews"])
    one = body["reviews"][0]
    individual = client.get(
        f"/api/v1/products/{product.id}/reviews/{one['review_id']}/analysis",
        headers=auth,
    )
    assert individual.status_code == 200
    assert individual.json()["suspicion_score"] == one["suspicion_score"]
    database_session.expire_all()
    listing_analysis_count = select(func.count(ReviewAnalysis.id)).where(
        ReviewAnalysis.raw_review.has(product_listing_id=listing.id)
    )
    assert database_session.scalar(listing_analysis_count) == 10

    again = client.post("/api/v1/internal/acquisition/reviews", headers=ingestion_headers(), json=payload)
    assert again.status_code == 200
    assert again.json()["duplicate_count"] == 10
    rerun = client.post(f"{summary_url}/run", headers=auth, params={"listing_id": listing.id})
    assert rerun.status_code == 200, rerun.text
    database_session.expire_all()
    assert database_session.scalar(listing_analysis_count) == 10
    assert rerun.json()["analyzed_reviews"] == 10
    ReviewAnalysisService().analyze_one(database_session, one["review_id"])
    database_session.commit()
    assert database_session.scalar(listing_analysis_count) == 10


def test_analysis_listing_scope_cannot_be_crossed(client: TestClient, database_session: Session) -> None:
    product, _listing, _seller = create_review_listing(database_session)
    _other_product, other_listing, _other_seller = create_review_listing(database_session, platform_code="priceoye")
    auth = authenticated_headers(client)
    path = f"/api/v1/products/{product.id}/review-analysis"
    assert client.get(path, headers=auth, params={"listing_id": other_listing.id}).status_code == 404
    assert client.post(f"{path}/run", headers=auth, params={"listing_id": other_listing.id}).status_code == 404


def test_same_day_burst_needs_five_reviews_and_stays_low_alone() -> None:
    at = datetime(2026, 3, 1, 9, tzinfo=timezone.utc)
    texts = [
        "Delivered on time and the phone works well so far",
        "Battery lasts two days with normal use, camera is average",
        "Packing was poor but the seller replaced the charger quickly",
        "Screen is bright outdoors, speaker could be louder though",
        "Bought it for my father, he finds the menus easy to use",
    ]
    four = [evidence(index, text, rating=4, at=at) for index, text in enumerate(texts[:4], 1)]
    assert "same_day_review_burst" not in analyze_review(four[0], four)["signals"]["applied_weights"]
    five = four + [evidence(5, texts[4], rating=4, at=at)]
    result = analyze_review(five[0], five)
    assert result["signals"]["same_day_review_count"] == 5
    assert result["signals"]["applied_weights"]["same_day_review_burst"] == 10
    assert result["suspicion_level"] == "low"
    next_day = evidence(6, texts[0], rating=4, at=at + timedelta(days=1))
    assert analyze_review(next_day, five + [next_day])["signals"]["same_day_review_count"] == 1


def test_reviewer_activity_counts_other_listings_on_the_same_day() -> None:
    at = datetime(2026, 3, 1, tzinfo=timezone.utc)
    review = evidence(1, "Great product, fast delivery, recommended to everyone", at=at, reviewer="buyer-9")
    others = []
    for identifier, listing_id in ((2, 501), (3, 502), (4, 502)):
        other = evidence(identifier, "Nice", at=at, reviewer="buyer-9")
        other.product_listing_id = listing_id
        others.append(other)
    # Two other listings (502 counted once) plus this one = three listings.
    result = analyze_review(review, [review], reviewer_history=others)
    assert result["signals"]["reviewer_same_day_listing_count"] == 3
    assert result["reviewer_anomaly_score"] == 10
    assert analyze_review(review, [review], reviewer_history=others[:1])["reviewer_anomaly_score"] == 0
    stranger = evidence(5, "Nice", at=at, reviewer="buyer-1")
    stranger.product_listing_id = 503
    assert analyze_review(review, [review], reviewer_history=others[:1] + [stranger])["reviewer_anomaly_score"] == 0


def test_text_model_tiers_and_missing_model() -> None:
    review = evidence(1, "This product is amazing and I love it so much, best purchase", rating=5)
    kwargs = {"text_threshold": 0.55, "text_model_version": "test-model"}
    assert analyze_review(review, [review], text_probability=0.95, **kwargs)["text_anomaly_score"] == 35
    flagged = analyze_review(review, [review], text_probability=0.60, **kwargs)
    assert flagged["text_anomaly_score"] == 20
    assert flagged["suspicion_level"] == "low"
    assert analyze_review(review, [review], text_probability=0.40, **kwargs)["text_anomaly_score"] == 0
    missing = analyze_review(review, [review])
    assert missing["text_anomaly_score"] == 0
    assert missing["signals"]["text_model_probability"] is None
    # The model alone reaches medium at most, never high.
    assert analyze_review(review, [review], text_probability=0.99, **kwargs)["suspicion_level"] == "medium"


def test_ingestion_stores_text_model_evidence(client: TestClient, database_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.review_text_model import TextModelScores

    seen: list[list[str | None]] = []

    def fake_scores(texts: list[str | None]) -> TextModelScores:
        seen.append(texts)
        return TextModelScores(probabilities=[0.95 if "template" in (t or "") else None for t in texts], threshold=0.41, model_version="test-model")

    monkeypatch.setattr(ReviewAnalysisService, "score_texts", staticmethod(fake_scores))
    product, listing, _seller = create_review_listing(database_session, platform_code="priceoye")
    payload = {
        "platform_code": "priceoye", "external_listing_id": listing.external_id,
        "source_url": "https://priceoye.pk/test-review-listing",
        "reviews": [
            {"external_review_id": f"model-{index}-{listing.id}", "rating": 5, "review_text": text,
             "reviewed_at": datetime(2026, 3, index + 1, tzinfo=timezone.utc).isoformat()}
            for index, text in enumerate(["this template review sounds generated by a machine for sure", "ok"])
        ],
    }
    assert client.post("/api/v1/internal/acquisition/reviews", headers=ingestion_headers(), json=payload).status_code == 200
    assert seen, "the service must ask the text model"

    body = client.get(f"/api/v1/products/{product.id}/review-analysis").json()
    by_text = {review["signals"]["text_model_probability"]: review for review in body["reviews"]}
    flagged = by_text[0.95]
    assert flagged["text_anomaly_score"] == 35
    assert flagged["signals"]["text_model_version"] == "test-model"
    assert flagged["suspicion_level"] == "medium"
    assert any("trained text model" in reason for reason in flagged["reasons"])
    assert by_text[None]["text_anomaly_score"] in (0, 3)


def test_phone_number_or_sale_offer_reads_as_advertisement_medium_never_high() -> None:
    advert = evidence(1, "i have google pixel 2 XL 4GB RAM AND 64 / SELL IN KARACHI 03218384103 condition 10 /10")
    result = analyze_review(advert, [advert])
    assert result["signals"]["advertisement"] is True
    assert result["signals"]["applied_weights"] == {"advertisement": 40}
    assert result["suspicion_level"] == "medium"
    assert "reads like an advertisement" in result["reasons"][0]
    for text in ("Contact +92 321 8384103 for this phone", "call 0321-838-4103", "for sale, whatsapp me please"):
        assert analyze_review(evidence(2, text), [])["signals"]["advertisement"] is True
    # Only a second signal, such as a strong text-model score, takes it to high.
    strong = analyze_review(advert, [advert], text_probability=0.99, text_threshold=0.41, text_model_version="m")
    assert strong["suspicion_score"] == 75 and strong["suspicion_level"] == "high"
    assert set(strong["signals"]["applied_weights"]) == {"advertisement", "text_model_strong"}


def test_advertisement_guard_ignores_specs_imei_and_pta_without_a_number() -> None:
    for text in (
        "PTA approved, original box, 10/10 condition. Very happy with it.",
        "IMEI 356938035643809 checked on the PTA site, original product.",
        "Price was 32,999 for the 8/256 model, good value.",
        # A long complaint quoting a helpline, and one that says the brand keeps selling faulty sets.
        "The watch never powered on. " * 12 + "I called their helpline 0300-6980729 and nobody answered.",
        "Worst mobile ever. They know these sets are faulty, yet they continue selling them. WhatsApp gets restricted too.",
    ):
        result = analyze_review(evidence(1, text), [])
        assert result["signals"]["advertisement"] is False
        assert "advertisement" not in result["signals"]["applied_weights"]


def test_question_only_and_product_name_only_add_no_weight_and_skip_text_model() -> None:
    model = {"text_probability": 0.99, "text_threshold": 0.41, "text_model_version": "m"}
    question = analyze_review(evidence(1, "dose it support video record slowmotion 1080@240fps or 720p@240fp?"), [], **model)
    assert question["signals"]["not_a_review"] == "question"
    assert question["suspicion_score"] == 0 and question["signals"]["applied_weights"] == {}
    assert "Looks like a question, not a review." in question["reasons"]
    title = "PANASONIC 1.5 TON INVERTER AC Model CS-UE18XKF-9"
    name = analyze_review(evidence(2, "PANASONIC 1.5 TON INVERTER AC Model CS-18XKF-9"), [], listing_title=title, **model)
    assert name["signals"]["not_a_review"] == "product_name_only"
    assert name["suspicion_score"] == 0


def test_not_a_review_guard_keeps_reviews_that_ask_or_name_the_product() -> None:
    asks = evidence(1, "Great phone, the battery is excellent and the camera is sharp. Does it support 5G?")
    assert analyze_review(asks, [])["signals"]["not_a_review"] is None
    long_question = evidence(2, " ".join(["word"] * 31) + "?")
    assert analyze_review(long_question, [])["signals"]["not_a_review"] is None
    named = evidence(3, "Panasonic 1.5 ton inverter AC is very good, cooling is fast and quiet")
    result = analyze_review(named, [], listing_title="PANASONIC 1.5 TON INVERTER AC Model CS-UE18XKF-9")
    assert result["signals"]["not_a_review"] is None
    # The text model still applies to an ordinary review.
    flagged = analyze_review(named, [], text_probability=0.95, text_threshold=0.41, text_model_version="m")
    assert "text_model_strong" in flagged["signals"]["applied_weights"]
