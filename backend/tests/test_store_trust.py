"""Store Trust Index (store-trust-v1)."""

from fastapi.testclient import TestClient

from app.services.store_trust_engine import MIN_RATINGS, StoreEvidence, score_store


def evidence(rating: float, count: int, *, analyzed: int = 0, flagged: int = 0, available: int = 0, fresh: int = 0):
    return StoreEvidence(
        rating_sum=rating * count,
        rating_count=count,
        analyzed_reviews=analyzed,
        flagged_reviews=flagged,
        available_listings=available,
        fresh_listings=fresh,
    )


def test_a_few_perfect_ratings_do_not_beat_a_long_good_record() -> None:
    prior = 4.0
    tiny = score_store(evidence(5.0, 3), prior)
    assert tiny.trust_score is None and tiny.trust_level == "insufficient_data"

    small = score_store(evidence(5.0, 40), prior)
    large = score_store(evidence(4.6, 1000), prior)
    assert small.bayesian_rating < large.bayesian_rating
    assert small.components["customer_rating"] <= large.components["customer_rating"]


def test_parts_without_evidence_are_left_out_and_weights_rescale() -> None:
    rating_only = score_store(evidence(4.6, 500), 4.6)
    assert set(rating_only.components) == {"customer_rating"}
    assert rating_only.trust_score == rating_only.components["customer_rating"] == 90
    assert any("Review integrity left out" in reason for reason in rating_only.reasons)

    full = score_store(evidence(4.6, 500, analyzed=200, flagged=20, available=100, fresh=50), 4.6)
    assert full.components == {"customer_rating": 90, "review_integrity": 90, "data_freshness": 50}
    assert full.trust_score == round(0.5 * 90 + 0.3 * 90 + 0.2 * 50) == 82
    assert full.trust_level == "high"


def test_levels_and_minimum() -> None:
    assert score_store(evidence(4.0, MIN_RATINGS - 1), 4.0).trust_level == "insufficient_data"
    stale = score_store(evidence(4.0, 300, analyzed=100, flagged=50, available=10, fresh=0), 4.0)
    assert stale.trust_level == "low"


def test_store_trust_api_is_public_and_labelled(client: TestClient) -> None:
    response = client.get("/api/v1/stores/trust")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["analysis_version"] == "store-trust-v1"
    assert body["stores"], "active platforms are listed"
    for store in body["stores"]:
        assert store["label"] == "VEXTRO estimate"
        assert store["reasons"]
        if store["trust_score"] is None:
            assert store["trust_level"] == "insufficient_data"
