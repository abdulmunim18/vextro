# Cold start and evaluation

The recommendation service is `cold_start.py`. It uses the tuned hybrid when the user has a useful rating history. It uses text the caller supplies when the user does not. It uses popularity only when neither of those is available. A product with no ratings is compared by its own text.

The hybrid weight is still alpha 1 with `rating_scale` normalization. That choice was made on the validation split and is not retuned here. Alpha 1 means the hybrid score is the content score. It does not, by itself, recommend anything to a user who has never left a positive rating.

These measurements use Amazon luxury-beauty ratings from `smartcat/Amazon_Luxury_Beauty_2018`. They are not VEXTRO customers, not Daraz or PriceOye, and not PKR. The cell-phone catalog is a different set of product ids and is not blended in.

## What the service does not use

The VEXTRO `users` table stores an account: name, email, password hash, active and verified flags, timestamps, and roles. It does not store age, gender, location, a budget, a preferred category, a preferred brand, or a search log. Notification preferences are email and push settings, not shopping taste.

This service does not read the account name or email, and it does not infer a sensitive attribute. Category, brand, budget, and search text are applied only when the caller puts them in the request. The beauty file did not collect those fields, so their quality is not a number in the table below. The fixture tests check that the filters do what they say.

## New user

A user id is required. A blank id is an error. An id that has never appeared in the ratings is not an error.

The service treats a history as useful when it contains a 3, 4, or 5 star rating of a product in the text index. A 1 or 2 star rating does not enter the content profile. At alpha 1 that history is not enough for the hybrid, so the service continues to the next step.

If the caller sends a selected category, a selected brand, a budget, or a search, those are hard filters and then a rank:

- A selected category or brand must match. The comparison ignores case.
- A budget keeps a product only when its price is present and inside the bounds. A missing price is not described as inside the budget.
- Search text is a TF-IDF cosine against the product documents. A query that is only stop words is ignored. A query with real words and no match returns an empty list.
- A stated preference that matches nothing stays empty. Popularity is not used to replace it.
- Ties go to the product more people rated, then the higher average rating, then the smaller product id.

The beauty catalog cannot exercise category or budget. Every metadata row is Luxury Beauty, the finer category lists are empty, and there is no price column. Category is left out of the TF-IDF document when every product shares one category, because the token cannot separate products.

## New product

A product id that is not in the catalog returns an empty list and the strategy `missing_product`. An eligible product is compared with the TF-IDF cosine of its document. The product itself is removed. The reason names only the fields that were actually in that document: name, description, brand, and specifications, plus category when the catalog has more than one category.

`B0000531EN`, AHAVA Bath Salts, has a description and no training rating. Its brand is blank. The reason is: "AHAVA Bath Salts has no ratings. Similar to AHAVA Bath Salts based on its name and description." The five nearest eligible products and their cosines are `B000LZ8UCE` 0.983236, `B003SR4KIU` 0.652979, `B004UQH5TO` 0.339609, `B000LZAXAG` 0.239071, and `B004UQH5V2` 0.227578.

## Popularity fallback

When the user has no useful rating and no useful stated preference, the list is eligible products that have at least one training rating:

1. Highest rating count.
2. Higher average rating when the counts tie.
3. Product id ascending when the count and the average both tie.

A product the user has already rated is skipped. If fewer than K products have been rated, the list is not filled with products that have never been rated. The score in the response is the rating count, not a rescaled number.

On the model fit without the test rating, the first two products are both essie Nail Color Polish with 440 ratings. `B0006PLMFQ` has average 4.259091 and is listed before `B000J4FGAG`, whose average is 4.256818. The next two also have the same count, 439, and the same average, 4.255125, so `B0058TE4WI` comes before `B007PORYUI` by product id. The caller-supplied id `evaluation-no-history` is not a VEXTRO account and is not in the rating file. Its response uses this order, with scores 440, 440, 439, 439, and 438. The top 20 rows are in `recommendation_evaluation.json`.

## Response

```json
{
  "user_id": "A0067293ETUPO6WG7DKU",
  "product_ids": ["B00LA5NKTM", "B00LA5NHXQ", "B007IFT0EW", "B000Q38512", "B00NOZI1TU"],
  "scores": [0.424239, 0.410827, 0.39548, 0.38863, 0.344607],
  "reason": "Recommended because it is similar to Clarisonic Acne Facial Cleansing Brush Head Replacement, which you rated 5 stars.",
  "model_version": "hybrid_v1",
  "strategy": "hybrid"
}
```

This reviewer has four earlier ratings. The scores are the hybrid scores. At alpha 1 they are the TF-IDF cosines. The held-out product is `B01740RSL2`, amika The Shield Style Extending Spray, rated 4. It is not in this list.

The values `user_id` 25, product ids 101, 105, and 109, and scores 0.94, 0.87, and 0.82 are an example of the response shape. They are not a VEXTRO customer and they were not produced by this model. Public catalog ids in this file are Amazon ASINs.

`strategy` is one of `hybrid`, `context`, `popularity`, `new_product`, `missing_product`, or `ineligible_product`. The reason is the evidence for that path. A hybrid reason does not mention a budget, a purchase, or a preferred category unless that signal was used.

## Evaluation

Each user with at least two ratings has a latest rating held out. A user with at least three also has the rating before that held out for the earlier alpha choice. This report scores the latest rating. The history is train plus validation only: 30,818 and 5,943 ratings. The test file has 6,102 ratings, of which 6,092 products are eligible. The catalog has 12,111 titled products. The test rating is not added to the profile, the neighbor model, or the popularity counts. The held-out product's title and description may be used, because that text is an item feature.

There is one relevant product per user, so MAP@K is the average of `1 / rank` when that product is inside K, and 0 otherwise. Precision@K is `1 / K` on a hit, which is Recall@K divided by K. Recall@K is 1 when the held-out product is in the top K. NDCG@K is `1 / log2(rank + 1)` for a hit at that 1-based rank. Catalog coverage is the number of distinct product ids in any top-K list, divided by the 12,111 eligible products.

The collaborative model is the saved item-based neighborhood. It stores 36,761 ratings, which matches train plus validation, so the file was reused and not overwritten. The content index was fit again for this run: 126,045 terms, neighbors not built, and the matrix was not saved as a new joblib. Thirteen eligible held-out products had no finite score on the collaborative arm, and thirteen had no finite score on the content arm.

| Arm | K | Hits | Precision | Recall | NDCG | MAP | Coverage | Products in some list |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Collaborative, alpha 0 | 5 | 608 | 0.019961 | 0.099803 | 0.086258 | 0.081831 | 0.193956 | 2,349 |
| Collaborative, alpha 0 | 10 | 701 | 0.011507 | 0.115069 | 0.091157 | 0.083832 | 0.246966 | 2,991 |
| Content, and hybrid alpha 1 | 5 | 1,025 | 0.033651 | 0.168253 | 0.143042 | 0.134759 | 0.39815 | 4,822 |
| Content, and hybrid alpha 1 | 10 | 1,338 | 0.021963 | 0.219632 | 0.159377 | 0.141334 | 0.556023 | 6,734 |
| Popularity | 5 | 20 | 0.000657 | 0.003283 | 0.003283 | 0.003283 | 0.000991 | 12 |
| Popularity | 10 | 145 | 0.00238 | 0.023802 | 0.009216 | 0.005337 | 0.001486 | 18 |
| Cold-start policy | 5 | 969 | 0.031812 | 0.159061 | 0.134394 | 0.126291 | 0.392949 | 4,759 |
| Cold-start policy | 10 | 1,283 | 0.02106 | 0.210604 | 0.15076 | 0.132868 | 0.551152 | 6,675 |

The content row and the hybrid row are the same ranking. Validation had already set alpha to 1. The collaborative hit count of 608 is this shared ranker. An earlier item-neighborhood evaluation of the same 6,092 rows reported 612 hits. The four-hit gap is the tie handling in the shared ranker.

Popularity Recall, NDCG, and MAP at 5 are the same value. Each of those 20 hits was in position 1. Coverage is 12 products rather than 5 because a user who already rated one of the most-rated products is shown the next product.

Of the 6,092 users, 5,977 had a 3, 4, or 5 star profile and were ranked by the hybrid. The other 115 had no such profile and no stored preference, so the service ranked them by popularity. That policy recalls 969 of 6,092 at K=5. The pure content arm is higher, at 1,025, because a user with no content profile still receives a hybrid score of 0 on every product the collaborative model can score, and the tie-break then uses neighbor evidence, rating count, and product id. The service does not present that tie-break as a recommendation.

### Products with no training rating

637 eligible held-out products are absent from the collaborative item index. All 637 are in the content index. Popularity has 0 hits on this subset at K=5 and at K=10, because a product with no training rating is not added to fill the list. The content arm recalls 56 of 637 at K=5 (0.087912; NDCG 0.058808; MAP 0.049241) and 84 of 637 at K=10 (0.131868; NDCG 0.072735; MAP 0.054817).

The figure is `ml/figures/recommendation_metrics.png`.

## Tests

`tests/test_cold_start.py` uses a fixture catalog with prices and two categories. The users are fixtures, not VEXTRO customers.

| Case | What the test checks |
|---|---|
| Existing active user | Hybrid strategy, and the products already rated are left out. |
| New user | No context, so the most-rated eligible product is first. |
| Limited activity | One 5-star rating stays on the hybrid path. |
| New product | Content neighbors, the product itself excluded, and the reason says it has no ratings. |
| Empty interaction history | Same popularity fallback as a new user. |
| Missing user | A blank id raises an error. |
| Missing product | Empty ids and the strategy `missing_product`. |
| Known budget | Only priced products inside the budget, including the budget in the reason. |
| Selected categories | Only the selected category, still inside the budget. |

A category that matches nothing stays empty. A search that is only the word "the" is not a preference and uses popularity. A search word that is not in the index stays empty. A catalog with one shared category does not cite category as a similarity field. The leave-one-out formulas are checked for a hit at rank 1, a hit at rank 2, and a miss.

From `ml`:

```text
python -m pytest tests/test_cold_start.py tests/test_hybrid_recommendations.py tests/test_content_recommendations.py tests/test_collaborative_filtering.py tests/test_personalization_preparation.py
```

That run passed 55 tests.

## Saved output

`python -m personalization.evaluate_recommendations`, from `ml`, writes:

- `ml/artifacts/personalization/recommendation_evaluation.json`
- `ml/artifacts/personalization/recommendation_response.json`
- `ml/figures/recommendation_metrics.png`

The notebook `ml/notebooks/12_cold_start_evaluation.ipynb` reads those files. It does not fit the models again. `collaborative_model.npz` is the saved item-based model from the earlier training run.

The API uses this same policy. `service.py` restores integer product ids, and `GET /api/v1/recommendations` passes the authenticated user id. The completion note is `MODULE_6_6_COMPLETION.md`.
