# Hybrid recommendations

The score is `alpha * content + (1 - alpha) * collaborative`. Alpha is configurable. On the validation split, the best value is 1. That means the tuned hybrid is the content score. A blend was measured, and it did not beat content.

The cell-phone TF-IDF model and the luxury-beauty collaborative model do not share products. The overlap is 0 product ids. Blending those two score lists would mix two catalogs. The content scores below use the same TF-IDF method on the beauty titles and descriptions, which is the catalog the rating model was trained on. These are Amazon.com luxury-beauty ratings, not VEXTRO customers and not phone reviews.

## Scores

Content is a TF-IDF cosine. The document is the title, the brand when one is present, and the description. 11,966 of 12,111 catalog products have a description. The fitted vocabulary has 126,045 terms. Every metadata row has the main category Luxury Beauty, and the finer category lists are empty, so category is not used as a feature and a reason never says the product matches a preferred category. There is no price, so a reason never mentions a budget.

A rating of 1 or 2 stars does not enter the content profile. A 3-star rating keeps half of the review weight. A 4 or 5 keeps the full review weight. The collaborative model still uses every star from 1 to 5. Missing ratings stay missing inside that model.

The collaborative score is the saved item-based model: cosine of user-mean-centered ratings, 40 neighbors, then a similarity-weighted average of the user's ratings, clipped to 1–5.

Those two numbers are not on the same scale. Cosine sits near 0–1. Stars sit on 1–5. Three normalizations were compared on the validation split:

- `rating_scale` clips cosine to 0–1 and maps a star rating from 1–5 onto 0–1.
- `user_minmax` rescales each user by the minimum and maximum of that user's candidates.
- `user_rank` replaces each score with its percentile rank among that user's candidates.

If a model has no score for a product, that side contributes 0. The 0 means "no score", not a stored rating of zero. A product the user has already rated is removed. A blank name, an inactive or unavailable product, or a non-positive price is removed when those columns exist. This catalog has titles and does not have price or availability flags.

## Tuning

For a user with at least two ratings, the latest rating is the test row. For a user with at least three, the rating before that is the validation row. Training has 30,818 ratings, validation 5,943, and test 6,102. Alpha and the normalization are chosen only on validation.

The rule is the highest hit rate at 5. If a rating-scale result is within 0.01 of that hit rate, rating scale is preferred, because it uses the star range and does not depend on the other candidates. If the hit rates are still equal, the smaller alpha is kept. Alpha 1.0 had the highest validation hit rate under all three normalizations, at 0.169252 (1,004 of 5,932). The tolerance did not change the choice.

On the rating scale, validation hit rate at 5 was 0.104181 at alpha 0, 0.156102 at alpha 0.5, 0.162508 at alpha 0.8, and 0.169252 at alpha 1. The curve is `ml/figures/hybrid_alpha.png`.

## Test comparison

The same ranker and the same eligible held-out products are used for all three arms. There are 6,092 eligible test rows.

| Arm | Alpha | Hits | Hit rate at 5 |
|---|---:|---:|---:|
| Collaborative | 0 | 608 | 0.099803 |
| Content | 1 | 1,025 | 0.168253 |
| Hybrid, tuned | 1 | 1,025 | 0.168253 |

Content is the better of the three under this protocol. The tuned hybrid matches it because validation assigned no weight to the collaborative score. The earlier standalone item-based evaluation hit 612 of these 6,092 rows. This shared ranker hits 608. The four-hit gap is the tie handling in the shared ranker.

A user with no ratings still gets an empty list. Collaborative filtering does not gain a cold-start fix from a tuned alpha of 1, and content still needs at least one positive rating.

## Example

`A0067293ETUPO6WG7DKU` has four earlier ratings. The held-out product is amika The Shield Style Extending Spray, rated 4. It is not in the top 5 of any arm.

The collaborative list is led by theBalm Mad Lash Mascara, predicted rating 5, because it is rated similarly to Klorane Dry Shampoo with Nettle (cosine 0.0431). The content list is led by a Clarisonic Sensitive brush head, cosine 0.424239, because the user rated a Clarisonic Acne brush head 5 stars. The third content result is an AHAVA hand cream that the rating model cannot score; the text match is the AHAVA hand cream the user rated 5 stars. The tuned hybrid list is the content list.

`new-user` returns no recommendations.

## Saved output

`python -m personalization.train_hybrid`, from `ml`, writes `ml/artifacts/personalization/hybrid_metrics.json` and `ml/figures/hybrid_alpha.png`. The notebook is `ml/notebooks/11_hybrid_recommendations.ipynb`.

`python -m pytest tests/test_hybrid_recommendations.py tests/test_content_recommendations.py tests/test_collaborative_filtering.py` passed 32 tests.

`hybrid.recommend` still returns an empty list when the user has no ratings. Stated preferences, a new product, and the popularity fallback are the cold-start service in `COLD_START_AND_EVALUATION.md`.
