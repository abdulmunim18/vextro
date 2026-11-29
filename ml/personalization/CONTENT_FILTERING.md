# Content-based filtering

Recommendations use TF-IDF cosine similarity on product text. No collaborative model was trained. The users in the examples are synthetic. The products are the public Amazon cell-phone catalog, not VEXTRO listings.

## Catalog

`ml/datasets/amazon_cell_phones/items.csv` has 792 products. 577 have a price and 215 do not. The price used is the lower of the listed amounts, in US dollars. A missing price stays empty and the product stays eligible. A price of zero would be removed, because a VEXTRO listing price must be positive.

The file has a title and a brand. It has no description and no specifications, so those fields are empty for all 792 products. Every row is a cell phone. That category is stored on the product and omitted from TF-IDF, because a token shared by every product cannot separate them.

## Text and similarity

The document is the cleaned product name plus the brand. Cleaning lowercases the text and keeps letters and numbers. TF-IDF uses unigrams and bigrams, English stop words, sublinear term frequency, and `min_df` 2. The fitted vocabulary has 1,788 terms.

Cosine similarity is the dot product of L2-normalized rows. Each product keeps its ten nearest neighbors in `ml/artifacts/personalization/content_neighbors.csv`. The full square matrix is not stored. The same search runs in chunks when the catalog is larger than 1,500 products.

A count-vector model was fit on the same tokens. For each product, the share of its five nearest neighbors with the same brand is 0.931818 for TF-IDF and 0.975758 for counts. The base rate, the chance that a random other product has the same brand, is 0.293057. Both are far above that base rate. The count model agrees with brand more often on this catalog. That comparison is not accuracy: there is no human judgment of which phones are similar. Recommendations use TF-IDF, which reduces the pull of a word repeated inside one long title.

Measured neighbors:

- Motorola I265 (`B0009N5L7K`) is nearest to five other Motorola phones. The closest is the Motorola C168i at cosine 0.593334.
- The OnePlus 2 (`B015FZLA8A`) is nearest to a Samsung Galaxy A7 at 0.386972, then to other OnePlus phones. The shared words are terms such as unlocked, LTE, and the screen size.
- The Samsung T301G prepaid phone (`B00280QJFU`) is nearest to a Huawei prepaid phone at 0.471242, then to other prepaid phones. "Prepaid" is doing much of that work.

## Weights

An action closer to acquiring the phone gets a higher default weight. The defaults are not learned.

| Interaction | Weight | Why |
|---|---:|---|
| View | 1 | The user looked at the product. |
| Click | 2 | The user opened it. |
| Review | 3 | The user wrote about it. This is not treated as a purchase. |
| Wishlist | 4 | The user saved it. |
| Cart | 4 | The user intended to buy it. Wishlist and cart are equal because neither event exists in VEXTRO, so there is no basis for ranking one above the other. |
| Purchase or verified purchase | 5 | The user acquired it. |

Pass a new map to replace any of these. A negative weight is rejected. Omitted keys keep the defaults.

If a rating is present, 1 and 2 stars add nothing, 3 stars keep half of the type weight, and 4 or 5 stars keep the full weight. A missing rating leaves the type weight unchanged. A 1-star review is not evidence that the user liked the product.

## What is left out

Phones and appliances are durable, so a purchased product is removed unless `allow_repeat_purchase` is true. A viewed product stays eligible. The same rule is the reason a consumable catalog can opt back in.

A product is also removed when its name is blank, `is_active` is false, `is_available` is false, or its price is present and not positive. This catalog has no active or available flags, so only the name and price rules can apply. Those flags are the VEXTRO listing rules, and the tests cover them.

## Examples

These four users are labeled `synthetic_method_demonstration` in `content_recommendations.json`.

The many-interaction user purchased the Samsung T301G, the Samsung a167, and the Samsung Smooth, and viewed the Motorola I265. The first recommendation is the Samsung a107 prepaid GoPhone (`B003MW0OIQ`, score 0.649661) because the user purchased several Samsung products. The third is the Motorola C168i (`B000SKTZ0S`, score 0.493199) because it is similar to the Motorola I265, which the user viewed. The three purchased Samsung ids are not in the list.

The one-interaction user purchased the Nokia Dual-Band Sprint phone (`B0000SX2UC`). The nearest recommendation is the Nokia 105 (`B0757B64H2`, score 0.332996). The second result is a Samsung Galaxy S4 at 0.260614, so a single short overlap does not keep every neighbor inside the same brand. The purchased phone itself is excluded.

A user with no interactions gets an empty list and the status `no_interactions`. A user whose only product id is absent gets `no_known_products`.

The real titles all contain indexable words, so none of the 792 products is an empty vector. The unit tests cover a product whose text is only stop words: it has no neighbors, and a user who purchased only that product gets no recommendation.

## Tests

`python -m pytest tests/test_content_recommendations.py tests/test_personalization_preparation.py` passed 20 tests. The notebook is `ml/notebooks/09_content_recommendations.ipynb`.
