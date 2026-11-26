# Collaborative filtering

Recommendations come from explicit star ratings. This is not the content model, and it is not a VEXTRO result.

The cell-phone 5-core file from the McAuley Lab is 169,122,970 bytes. A download from that host ran at about 10 KB/s, so it was stopped and the partial file was deleted. The model below is trained on `smartcat/Amazon_Luxury_Beauty_2018`, a Hugging Face copy of the Amazon Reviews 2018 Luxury Beauty 5-core set. The ratings are Amazon.com luxury-beauty stars. They are not phone ratings, not Daraz or PriceOye reviews, and not VEXTRO customers. The file has no price column, so nothing here is a PKR or USD price.

## The matrix

Each row is a `reviewerID`. Display names are not used. Each column is a product `asin`. The value is the star rating, an integer from 1 to 5. If the same person rated the same product more than once, the later timestamp is kept.

A missing user-product pair is left out of the sparse matrix. It is not stored as zero, and it is not treated as a dislike. This file has no views, clicks, or purchases, so the content-model weights are not these values.

Measured after that cleaning:

| | |
|---|---:|
| Ratings | 42,863 |
| Users | 6,107 |
| Products with a rating | 6,085 |
| Training ratings | 36,761 |
| Training products | 5,529 |
| Test ratings | 6,102 |
| Median ratings per user | 5 |
| Global training mean | 4.269960 |

Star counts are 1,746 ones, 2,088 twos, 4,659 threes, 8,854 fours, and 25,516 fives. The timestamps run from 2004-06-29 through 2018-09-24.

The training matrix is 6,107 by 5,529 and stores 36,761 ratings. The other cells are unobserved. Products that appear only as someone's held-out rating are not columns. That is why the training matrix has 5,529 products rather than 6,085.

The metadata table has 12,299 rows. 12,111 have a title and are the catalog used for names and eligibility. 12,099 of those titles have no brand.

## Split

For each user with at least two ratings, the latest rating is the test row. A tie in time is broken by product id. Users with one rating stay in training and are not test labels. The test rows are not used to fit neighbors, factors, or the popularity counts.

## Models that were compared

Four models were fit on the training ratings. The observed set has 36,761 ratings, which is small enough to fit an explicit factorization as well as the two neighborhood models. One model is saved. The other three are the comparison, not extra recommenders.

| Model | What it predicts | RMSE | MAE | Hit rate at 5 | Hits |
|---|---|---:|---:|---:|---:|
| Popularity | Item mean. Rank is the number of ratings. | 1.228052 | 0.901465 | 0.003283 | 20 |
| Item-based | Cosine of user-mean-centered item vectors. Top 40 positive neighbors. The score is the similarity-weighted average of the user's own ratings of those neighbors, clipped to 1–5. With no positive neighbor, the score is the item mean. | 1.144656 | 0.742242 | 0.10046 | 612 |
| User-based | Cosine of mean-centered user vectors. Top 40 positive neighbors. The score is the user's mean plus a similarity-weighted average of the neighbors' mean-centered ratings, clipped to 1–5. | 1.077936 | 0.676531 | 0.0261 | 159 |
| Matrix factorization | Biased stochastic gradient descent on observed ratings only: global mean + user bias + item bias + a dot product of 8 factors. 20 epochs, learning rate 0.01, regularization 0.05, seed 42. Missing ratings are not trained as zeros. | 1.041881 | 0.75285 | 0.004596 | 28 |

Hit rate uses the 6,092 test products that have a catalog title. Ten test products have no title and are left out of the rate. A random top 5 among the eligible training products the user has not already rated would hit at 0.000906.

The saved model is item-based. The rule, fixed before looking at the numbers, is: take the highest hit rate at 5; if two models are within 0.01, take the lower RMSE; if the RMSE values are still within 0.01, take item-based. Item-based hit rate 0.10046 is more than 0.01 above user-based 0.0261, so the RMSE comparison is not used. Matrix factorization has the lowest RMSE and a weak hit rate. Popularity is weaker than all three collaborative models on RMSE and weaker than item-based and user-based on hit rate. Item-based is the recommender because the task is ranking, not because it is the most accurate rating predictor.

Neighborhoods store 40 neighbors per row. The full user-user or item-item matrix is not stored. A query walks the products that user rated, through an inverse neighbor list, rather than comparing that user with every other user.

When several products have the same predicted rating, the one supported by more of the user's own ratings comes first. If that count also ties, the product more people have rated comes first.

## What is left out

A product the user has already rated is removed. A blank name is removed. `is_active` false, `is_available` false, or a price that is present and not positive is removed. Those are the VEXTRO listing rules. This beauty catalog has titles and does not have price, active, or available columns, so only the name rule and the already-rated rule apply. The unit tests cover an unavailable product and a price of zero.

## Cold start

A user id that is not in the training matrix, or a user with no ratings, gets `profile_status` `no_interactions`, `cold_start` true, and an empty list. Collaborative filtering has nothing to compare.

A product with no training ratings has no column. It cannot be scored and it is not recommended. Catalog product `B0000531EN` is one of those. Of the 6,092 titled test products, 637 were absent from the training matrix. They count as misses. Collaborative filtering does not fill either gap. The content model is a separate path and is not called from this recommender.

## Examples

These are real reviewer ids from the luxury-beauty file.

`AYXRDFDORQFBB` has four training ratings: La Roche-Posay Anthelios at 4, blinc Eyebrow Mousse at 5, an MDSolarSciences balm at 3, and blinc Mascara at 3. The top five predictions are all 5.0, and each one is supported only by the eyebrow mousse. The mousse was rated 5, so the weighted average is 5. The other three ratings are not neighbors of these five products. Because the predicted rating and the support count both tie, the list is ordered by how many people rated the product: the Crabtree & Evelyn hand therapy (18 ratings, cosine 0.0468 with the mousse), then ColorProof conditioner (14, cosine 0.0196), another Crabtree hand cream (11, cosine 0.0538), an Elemis exfoliator (5, cosine 0.2439), and an ELEMIS cleansing balm (4, cosine 0.2496). The stronger cosine is not first, because the predicted ratings are tied.

`A2GJX2KCUSR0EI` has 118 training ratings. The first recommendation is Mario Badescu Buffering Lotion, predicted 5.0, because it is rated similarly to Mario Badescu Alpha Grapefruit Cleansing Lotion (cosine 0.1303). Three of the user's ratings support that score, and 55 people rated the lotion.

`new-user` returns no recommendations. `B0000531EN` is a catalog product with no training ratings, so it is not in the model.

## Figures

The matrix sample is the users who rated the most of the 12 most frequent products. Several of those products are essie nail-color shades. `B0006PLMFQ` and `B000J4FGAG` are both titled "essie Nail Color Polish". Each has 440 training ratings, 439 users rated both, and their cosine is 0.818244. Gray cells in the item-similarity figure are pairs that are not in each other's stored top 40.

The user-similarity figure is the neighborhood of `A18R90JU5L0P9X`. The closest user is `A3SF8D9FJ37SLZ`. Each of them rated 3 products, all 3 are shared, and the cosine is 1.0. That is agreement on a short overlap, not a long history.

## Saved model and tests

`python -m personalization.train_collaborative`, run from `ml`, writes:

- `ml/artifacts/personalization/collaborative_metrics.json`
- `ml/artifacts/personalization/collaborative_model.json`
- `ml/artifacts/personalization/collaborative_model.npz`
- `ml/artifacts/personalization/collaborative_ratings.npz`
- `ml/artifacts/personalization/collaborative_users.csv`
- `ml/artifacts/personalization/collaborative_products.csv`
- the four figures in `ml/figures/`

`load_collaborative_model` reads that directory and reproduces the recommendations. The notebook is `ml/notebooks/10_collaborative_filtering.ipynb`.

`python -m pytest tests/test_collaborative_filtering.py` passed 11 tests.
