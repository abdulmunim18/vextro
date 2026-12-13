# Store Trust Index (`store-trust-v1`)

A score from 0 to 100 for each store VEXTRO compares (Daraz, PriceOye,
Shophive, Friends Home, Jalal, Telemart). It is labelled **VEXTRO estimate**
everywhere: it is not the store's own rating and not proof that a store is
safe or unsafe. Code: `backend/app/services/store_trust_engine.py` (formula)
and `store_trust_service.py` (evidence). API: `GET /api/v1/stores/trust`
(public). The product page shows it beside every offer the store sells
itself ("Sold by the store"); Daraz offers from separate sellers keep the
seller trust badge (`docs/seller-trust-analysis.md`).

Why it exists: only Daraz has separate sellers. PriceOye and the other stores
sell their own stock, so their listings have no seller and seller trust never
covered them.

## Parts

| Part | Weight | Score 0-100 | Needs |
|---|---:|---|---|
| Customer rating | 0.5 | `(B - 1) / 4 × 100`, B = Bayesian average rating | at least 30 ratings |
| Review integrity | 0.3 | share of the store's analysed reviews that `review-risk-v3` did **not** flag medium or high | at least 30 analysed reviews |
| Data freshness | 0.2 | share of the store's available listings VEXTRO checked in the last 7 days | at least one available listing |

Bayesian average: `B = (30 × m + Σ rating × count) / (30 + Σ count)`, where
the sums run over the store's listings that have ratings and `m` is the mean
rating over all stores. Thirty "prior" ratings at the overall mean pull a
store with few ratings towards the middle, so 40 ratings of 5.0 do not beat
1,000 ratings of 4.6 (tested in `backend/tests/test_store_trust.py`).

`score = Σ weight × part / Σ weight of the parts present`, rounded. A part
without enough evidence is left out, the others are rescaled, and the reasons
say which part was left out. Levels: **high** at 80 or more, **moderate**
60-79, **low** below 60. A store with fewer than 30 ratings gets no score
and the level `insufficient_data` ("not enough data" on the page).

## Evidence returned

Rating count and rated listings, analysed and flagged reviews, available and
fresh listings, time of the last check, the part scores, the Bayesian
rating, and plain-language reasons. The index is computed on request from
the stored data; nothing is persisted, so it always matches the current
crawl, review-risk and freshness state.

## Limits

- Listing ratings come from each store's own page (Daraz, PriceOye) or its
  review widget (Friends Home); stores that publish no ratings (Shophive,
  Jalal, Telemart today) stay at "not enough data".
- Review integrity inherits the limits of review-risk-v3
  (`docs/review-risk-analysis.md`). It covers only stores whose review text
  VEXTRO collects. Daraz review text was not collected before 10 Dec 2026
  (robots.txt was obeyed). Since then it is read through the proxy pool: the
  smartphone crawl of 12 Dec 2026 stored 1,314 Daraz reviews, and the product
  page shows them in Daraz's box with their review-risk results.
- Freshness measures VEXTRO's own crawl, not the store's behaviour. A store
  VEXTRO has not crawled recently scores lower until the next crawl; this is
  intentional, because old prices and stock are less trustworthy.
- Ratings are not adjusted for category or price level, and the weights are
  a design choice, not fitted to outcomes. There is no ground truth for
  "trustworthy store", so no accuracy is claimed.
- PriceOye review ratings were all stored as 5 stars until 3 Dec 2026 (see
  `docs/review-data-foundation.md`); the index is only as good as the ratings
  after the next PriceOye crawl.
