# Personalization

Module 6.6 ranks products from what a signed-in shopper does on VEXTRO
(`behaviour.py`, measured by `evaluate_behaviour.py`; results in
`MODULE_6_6_COMPLETION.md`). This package also inspects the VEXTRO schema and
keeps the earlier ratings models. It does not create user activity. The
integration entry point is `service.py`.

## What VEXTRO has

The product side is defined: `users`, `canonical_products`, `categories`,
`brands`, `product_variants`, and `product_listings`. A product description
and its specifications are columns on `canonical_products`. A price is the
listing price on `product_listings`, with its currency.

`user_events` stores product views, searches, comparisons and store clicks of
signed-in consumers. Saved products and active price alerts are read from their
own tables. There is no cart or purchase history, because VEXTRO does not sell.

`price_alerts` records a target price. `sales_records` records an SME import
and has no consumer user id. `competitor_watchlists` is an SME competitor
monitor. None of those is a view, a click, or a purchase, and the ranker uses
only the price alerts, as a statement of interest.

## Live database

PostgreSQL 16 is installed and running on this machine. This workspace has
no `backend/.env`, so the inspection does not connect and does not report
zero rows. Set `DB_PASSWORD` and run:

```text
python -m personalization
```

from the `ml` directory. The command writes
`ml/artifacts/personalization/inspection.json`.

## Public demonstration data

The suitable public dataset is Amazon Reviews 2023, category Cell Phones and
Accessories, published by the McAuley Lab. A review stays a `review`. A
record with `verified_purchase` true becomes `verified_purchase`. The code
does not relabel either event as a view or a click.

The files were not downloaded. The review file is listed at 9.34 GB and the
metadata file at 4,015,159,840 bytes. The dataset card lists 11.6 million
users, 1.3 million items, and 20.8 million ratings. Those are the publisher's
figures, not a count made in this workspace.

The older cell-phone file in `ml/datasets/amazon_cell_phones/reviews.csv` is
not an interaction dataset. It has 82,815 rows and no user id. The `name`
column is a display name: 8,812 rows say "Amazon Customer", 6 names are
missing, and 55,972 names are distinct.

## Content-based recommendations

`content.py` builds a TF-IDF profile from the products a user liked. Purchase weighs more than a view, and the weights can be replaced. Purchased phones are left out because a phone is a durable product. The public catalog run, the neighbor file, and the labeled synthetic examples are described in `CONTENT_FILTERING.md`. The notebook is `ml/notebooks/09_content_recommendations.ipynb`.

## Collaborative filtering

`collaborative.py` recommends from explicit star ratings. The trained model is item-based cosine similarity on Amazon luxury-beauty ratings, not on VEXTRO users and not on the cell-phone catalog. A user or a product with no ratings gets no collaborative recommendation. The measured comparison, the saved model, and the figures are described in `COLLABORATIVE_FILTERING.md`. The notebook is `ml/notebooks/10_collaborative_filtering.ipynb`.

## Hybrid recommendations

`hybrid.py` blends the TF-IDF content score and the item-based rating score with a configurable alpha. The two original models do not share product ids, so the blend is fit on the luxury-beauty catalog. Validation selects alpha 1, which keeps the content score. The comparison is in `HYBRID_FILTERING.md`. The notebook is `ml/notebooks/11_hybrid_recommendations.ipynb`.

## Cold start and evaluation

`cold_start.py` is the recommendation service. A user with a positive rating uses the tuned hybrid. A caller can also send selected categories, brands, a budget, or search text. A product with no ratings is compared by its text. A user with no useful history and no stated preference receives eligible products ordered by how many people rated them. The held-out Precision, Recall, NDCG, MAP, and catalog coverage are in `COLD_START_AND_EVALUATION.md`. The notebook is `ml/notebooks/12_cold_start_evaluation.ipynb`.

## Recommendation service

`service.py` is the reusable ranker. It prepares the product text, fits the
content index, fits an item model on supplied star ratings, and calls the
cold-start policy. The tuned weight remains alpha 1 with rating-scale
normalization. A catalog with no ratings uses an empty item model, so the
response says that no product has been rated.

`GET /api/v1/recommendations` is the consumer route. The user id comes from
the access token. The products come from `canonical_products`, `categories`,
`brands`, `product_variants`, and `product_listings`; interactions from
`user_events`, saved products and price alerts. `POST` and `DELETE
/api/v1/recommendations/events` record and erase the shopper's own actions.

`POST /api/v1/internal/ml/recommendations/infer` ranks a catalog sent in the
request. It requires `X-Ingestion-Key` and does not open the database. The
saved luxury-beauty model is used only when the caller asks for
`saved_beauty` and the product ids overlap. A VEXTRO integer id does not
overlap those Amazon ids, and the route then returns 422 rather than
blending the two catalogs.

The sample request and the response produced from it are in
`samples/recommendation_request.json` and
`samples/recommendation_response.json`. `fixture-user` and `other-rater`
are labels in that request, not VEXTRO accounts. The measured luxury-beauty
recommendation remains
`ml/artifacts/personalization/recommendation_response.json`.

## Tests

```text
python -m pytest tests/test_behaviour_recommendations.py tests/test_recommendation_service.py tests/test_cold_start.py tests/test_hybrid_recommendations.py tests/test_content_recommendations.py tests/test_collaborative_filtering.py tests/test_personalization_preparation.py
```

from `ml/`, and `python -m pytest tests/test_recommendation_events.py` from `backend/`.
