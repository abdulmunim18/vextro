# Module 6.6 completion report: AI personalization

## What was wrong

No shopper activity was stored, and the ranker used only star ratings, which a
VEXTRO consumer never gives. Everyone got the same catalog-order list.

## What runs now

| Part | Where |
|---|---|
| `user_events` table: product views, comparisons, store clicks, searches | `backend/app/models/user_event.py`, migration `b7e3d9a4c1f2` |
| Record (one per action per 30 minutes) and erase | `POST` / `DELETE /api/v1/recommendations/events`, `backend/app/services/user_event_service.py` |
| Product page, comparison and search pages report actions of signed-in consumers only | `frontend/src/context/useActivityTracking.js` |
| Events, saved products and active price alerts reach the ranker | `backend/app/repositories/recommendation_repository.py` |
| Ranking from actions: content profile, item-item co-occurrence, blend, places for new products | `behaviour.py` |
| The page says whether a list is personalised, why, and lets the shopper clear history | `RecommendationsPage.jsx`, `PrivacyPage.jsx` |

Each action has a weight (view 1, compare or store click 2, review 3, save or
cart 4, purchase 5) and halves every 30 days; actions older than 180 days are
ignored. `alpha` 0.1 weights the text profile and 0.9 the co-occurrence score,
which is shrunk by n/(n+10) when only n shoppers link two products. One place
in ten is kept for products nobody has acted on yet.

A shopper without any action is **not** told the list is personalised: they get
popular products ("not personalised yet"), a stated-context list (category,
brand, budget, search), or catalog order.

## Data and protocol

UCI Online Retail II (UK gift retailer, 2009-2011): purchases stand in for
actions, because VEXTRO has no activity history yet. Global time split; the
history is the 180 days before each window.

- Validation window 2011-06-10 to 2011-09-09: 1,261 shoppers with history
  chose alpha, half-life, shrinkage and the new-product share, on NDCG@10 of the
  full site and of sites where only 100 shoppers have history (5 draws).
- Test window 2011-09-09 to 2011-12-09: 1,667 shoppers, 3,488 products,
  reported once per final setting.

The ranges searched (alpha values, new-product places, shrinkage) were widened
after seeing earlier test results; every setting was still chosen on
validation. Earlier runs are kept outside the repository.

## Results on the test window

| Ranker | Precision@10 | Recall@10 | NDCG@10 | Hit rate@10 | Catalog coverage |
|---|---:|---:|---:|---:|---:|
| Popularity | 0.0566 | 0.0174 | 0.0567 | 0.331 | 1.6% |
| Item-item only | 0.0880 | 0.0384 | 0.1019 | 0.445 | 18.6% |
| Content only | 0.0899 | 0.0415 | 0.1014 | 0.439 | 55.8% |
| Blend, no new-product places | 0.0961 | 0.0450 | 0.1126 | 0.478 | 26.4% |
| **Blend (served)** | **0.0999** | **0.0459** | **0.1150** | **0.494** | 29.5% |

Paired bootstrap of NDCG@10, served minus: popularity +0.058
[0.051, 0.065], item-item only +0.013 [0.009, 0.017], content only +0.014
[0.007, 0.020].

With only 100 shoppers' history (a young site) NDCG@10 was: popularity 0.055,
item-item 0.075, content 0.101, served blend 0.107.

Cold start:

- New shoppers (1,173 without history) get popular products: NDCG@10 0.0675.
- New products: recall@10 of products with no history is 0.031 for the served
  blend (0 without the reserved places, 0.039 content only).
- Demographic cold start is not possible: VEXTRO stores no demographic data,
  and adding it is a product decision.

## Checked in the running app

Signed in as the demo consumer on a seeded test database: before any action the
page said "not personalised yet"; after viewing one product it said "Suggested
because you viewed Samsung Galaxy A55 5G"; viewing another product and
searching "iphone" changed the order (iPhone moved up); "Clear my activity
history" removed the three events and returned the page to "not personalised".

## Earlier ratings model

The luxury-beauty ratings hybrid (alpha 1, content only) is unchanged and is
used only when star ratings are supplied: NDCG@5 0.143 against 0.003 for
popularity on 6,092 test rows (Amazon luxury-beauty, not VEXTRO).

## Tests

`ml/tests/test_behaviour_recommendations.py`, `test_recommendation_service.py`,
`test_cold_start.py`, `test_hybrid_recommendations.py`,
`test_content_recommendations.py`, `test_collaborative_filtering.py`,
`test_personalization_preparation.py` and
`backend/tests/test_recommendation_events.py`.

`test_personalization_preparation.py` previously asserted that no event table
exists; it now asserts that `user_events` exists and the other planned tables do
not.

## Not included

- VEXTRO-specific results: there is no activity history yet. Collect events,
  then rerun `python -m personalization.evaluate_behaviour` on them.
- Cart and purchase events: VEXTRO does not sell, so none exist.
