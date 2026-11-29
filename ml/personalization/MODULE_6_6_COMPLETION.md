# Module 6.6 completion report

Module 6.6 now has one recommendation service. It prepares product text, scores that text with the existing TF-IDF index, scores explicit star ratings with item-based collaborative filtering, combines them with the tuned hybrid, and applies the cold-start policy, the explanation, and the eligibility rules. No model was retrained. Alpha was not tuned again. Authentication and roles were not changed. No table was added.

## What the service returns

The response always has `user_id`, `product_ids`, `scores`, `reason`, and `model_version`. `model_version` is `hybrid_v1`. `user_id` is the id the caller already had: the access token on the consumer route, or the id in the inference request. Integer ids stay integers. Scores are the ranker's scores.

The tuned hybrid is alpha 1 with rating-scale normalization. Validation selected that pair. At alpha 1 the numeric score is the content cosine, and the collaborative model still supplies the rating counts used by the popularity path.

The reason explains the first product. A hybrid reason names the rated product that the text was compared with. A context reason names the category, brand, budget, or search text supplied on that request. A popularity reason says the list is the eligible products the most people rated. With no ratings at all, the reason says the list follows catalog order and every score is 0.

## Routes

`GET /api/v1/recommendations` requires a consumer access token. The user id is the token subject. Query parameters are `limit` (1 to 20, default 5), repeatable `category`, repeatable `brand`, `budget_min`, `budget_max`, and `search`. A missing token returns 401. An account without the consumer role returns 403. An inverted budget or a limit outside 1 to 20 returns 422.

The products are read from `canonical_products`, `categories`, `brands`, `product_variants`, and `product_listings`. The price is the lowest available listing price on an active variant. A product with variants but no available listing is not eligible. A product with no variant yet stays eligible and has no price. A blank name, an inactive product, an unavailable product, and a price that is present but not positive are dropped. Marketplace `review_count` and `product_community_ratings` are not used as this account's history.

`POST /api/v1/internal/ml/recommendations/infer` requires `X-Ingestion-Key`. The catalog and the ratings are in the request. It does not open the database. `collaborative_model` defaults to `fit_interactions`, which fits an item model on the supplied stars. `saved_beauty` loads the trained luxury-beauty model only when at least one product id overlaps that model. A catalog of VEXTRO integer ids does not overlap those Amazon ids, and the route returns 422.

Both routes are registered in `backend/app/main.py`.

## Sample produced by the service

`fixture-user` and `other-rater` are labels in the request. They are not VEXTRO accounts. The products are a fixture catalog, not the live database. The response below is what `RecommendationService` returned for `samples/recommendation_request.json`.

`fixture-user` rated Rose lotion 5 stars. That product is left out. Hidden oil is unavailable and Retired balm is inactive, so both are left out. Rose cream is first because its text is the closest to the rated lotion. Mint soap stays in the list with cosine 0, which means its text did not overlap that lotion. The reason belongs to the first product.

```json
{
  "user_id": "fixture-user",
  "product_ids": ["rose2", "mint1"],
  "scores": [0.516739, 0.0],
  "reason": "Recommended because it is similar to Rose lotion, which you rated 5 stars.",
  "model_version": "hybrid_v1"
}
```

An account with no ratings and canonical products 2 and 10 gets catalog order:

```json
{
  "user_id": 25,
  "product_ids": [2, 10],
  "scores": [0.0, 0.0],
  "reason": "No product has been rated, so this list follows catalog order.",
  "model_version": "hybrid_v1"
}
```

That user id is the token subject in the test, not a customer looked up from PostgreSQL. The same call with product ids 101, 105, and 109 also returns those ids in numeric order, scores 0, 0, and 0, and the catalog-order reason. The category name on those fixture products is Electronics, and the reason does not mention it, because no category was selected on the request.

## Measured luxury-beauty ranking

The held-out ranking was already computed and was not run again. The source is Amazon luxury-beauty ratings, not VEXTRO and not PKR. The saved item-based model still has 36,761 stored ratings and was not overwritten. Alpha remains 1. Eligible test rows: 6,092. Catalog products: 12,111.

| Ranker | Hits@5 | Precision@5 | Recall@5 | NDCG@5 | MAP@5 |
|---|---:|---:|---:|---:|---:|
| Collaborative, alpha 0 | 608 | 0.019961 | 0.099803 | 0.086258 | 0.081831 |
| Content and hybrid, alpha 1 | 1025 | 0.033651 | 0.168253 | 0.143042 | 0.134759 |
| Popularity | 20 | 0.000657 | 0.003283 | 0.003283 | 0.003283 |
| Cold-start policy | 969 | 0.031812 | 0.159061 | 0.134394 | 0.126291 |

The measured recommendation for reviewer `A0067293ETUPO6WG7DKU` is in `ml/artifacts/personalization/recommendation_response.json`. The five response fields are:

```json
{
  "user_id": "A0067293ETUPO6WG7DKU",
  "product_ids": ["B00LA5NKTM", "B00LA5NHXQ", "B007IFT0EW", "B000Q38512", "B00NOZI1TU"],
  "scores": [0.424239, 0.410827, 0.39548, 0.38863, 0.344607],
  "reason": "Recommended because it is similar to Clarisonic Acne Facial Cleansing Brush Head Replacement, which you rated 5 stars.",
  "model_version": "hybrid_v1"
}
```

Those product ids are Amazon ASINs. The service refuses to apply that collaborative model to a VEXTRO catalog.

## Database

The live database was not queried. This workspace has no `backend/.env`, and no password was recovered. The catalog statement was compiled in the unit test. It reads the five existing tables named above and does not mention `raw_reviews` or `user_product_interactions`. `list_recorded_interactions` returns an empty list and does not open a session.

Views, clicks, searches, wishlist rows, cart rows, purchases, and account ratings are still absent. The proposed table and the function the backend owner would replace are in `PROPOSED_INTERACTIONS.md`. That file is not a migration. A view or a purchase with no star rating is not treated as a review by the current ranker.

`GET /api/v1/watchlist` remains unimplemented. Age, gender, and location are not accepted and are not read from `users`.

## Tests

From `ml`, with `PYTHONPATH` including `.pydeps`:

```text
python -m pytest tests/test_recommendation_service.py tests/test_cold_start.py tests/test_hybrid_recommendations.py tests/test_content_recommendations.py tests/test_collaborative_filtering.py tests/test_personalization_preparation.py
```

72 passed. The 17 tests in `tests/test_recommendation_service.py` cover the ranker and both routes. The inference route returned the fixture response above. A missing ingestion key returned 401. An `age` field and a `saved_beauty` request on product id 2 returned 422. The consumer route, with the catalog and the ratings supplied by the test instead of PostgreSQL, returned user 25, product ids `rose1` then `mint1`, and scores 2 and 1. A missing token returned 401. An SME role returned 403. `budget_min=30` with `budget_max=10`, and `limit=0`, returned 422. An empty catalog returned empty `product_ids` and empty `scores`.

The full application module was not imported in that run. This interpreter does not have `pwdlib`, which the existing auth module imports, and there is no `backend/.env`. The two routers were mounted on a small FastAPI app, and the database dependency was replaced so PostgreSQL was not contacted.

## Files

- `ml/personalization/service.py` — catalog preparation, model loader, ranker
- `ml/personalization/contracts.py` — request and response schemas
- `backend/app/schemas/recommendations.py` — re-exports those schemas
- `backend/app/repositories/recommendation_repository.py` — existing catalog query
- `backend/app/services/recommendation_service.py` — account entry point
- `backend/app/api/routes/recommendations.py` — both routes
- `backend/app/main.py` — router registration
- `ml/personalization/samples/recommendation_request.json`
- `ml/personalization/samples/recommendation_response.json`
- `ml/personalization/PROPOSED_INTERACTIONS.md`
