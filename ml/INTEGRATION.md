# Module integration

Modules 6.4, 6.5, 6.6 and 6.9 are called from the existing FastAPI application
with the existing access tokens, role checks and ingestion key. Each module has
a completion report with its data, measurements and limits:

- 6.4: `price_forecasting/MODULE_6_4_COMPLETION.md`
- 6.5: `sentiment/MODULE_6_5_COMPLETION.md`
- 6.6: `personalization/MODULE_6_6_COMPLETION.md`
- 6.9: `demand_forecasting/MODULE_6_9_COMPLETION.md`

## Where the code sits

| Module | Service | Backend | Artifacts the app reads |
|---|---|---|---|
| 6.4 Price | `price_forecasting/engine.py`, `inference.py` | `routes/price_intelligence.py`, `forecast_integration.py`, `services/price_forecast_publisher.py`, `price_insights_service.py` | `artifacts/price_forecasting/lstm/` |
| 6.5 Sentiment | `sentiment/classifier.py`, `service.py` | `routes/product_catalog.py` (`review-insights`), `review_nlp.py`, `services/review_nlp_service.py` | `artifacts/sentiment_multilingual/` (`selection.json` picks the model; without it, TF-IDF) |
| 6.6 Personalization | `personalization/service.py`, `behaviour.py` | `routes/recommendations.py`, `services/recommendation_service.py`, `user_event_service.py` | `artifacts/personalization/behaviour_config.json` |
| 6.9 Inventory | `demand_forecasting/service.py`, `engine.py` | `routes/smart_inventory.py`, `services/smart_inventory_service.py`, `sme_dashboard_service.py` | `artifacts/demand_forecasting/engine_policy.json` |

`shared/model_cache.py` keeps a loaded artifact until its size or modification
time changes. The API starts without torch or transformers installed; the
sentiment page then uses the TF-IDF model and price forecasts leave the LSTM
out.

## Routes the pages use

| Method and path | Who | Page |
|---|---|---|
| `GET /api/v1/products/{id}/forecast` | public | Product page, price forecast |
| `GET /api/v1/products/{id}/price-insights` | public | Product page, best value and unusual moves |
| `GET /api/v1/products/{id}/review-insights` | public | Product page, Reviews tab |
| `GET /api/v1/recommendations` | consumer | Recommendations page |
| `POST` / `DELETE /api/v1/recommendations/events` | consumer | Product, comparison and search pages; "Clear my activity history" |
| `GET /api/v1/sme/organizations/{org}/products/{id}/inventory-advice` | SME member | SME inventory page |
| `GET /api/v1/sme/organizations/{org}/dashboard/demand-forecast` | SME member | SME demand forecast page |

The `POST /api/v1/internal/ml/...` inference routes need `X-Ingestion-Key` and
take their data in the request.

## Database

Six migrations are new to main. `d4e8c91f2a73`, `e7a2b35c9f81` and
`f8b5d241ab6c` create the review sentiment, recommendation and demand forecast
tables, `d9b2e6f4a1c7` merges that history with main's, `a1f4c8e2b7d3` adds
evaluation columns to `price_forecasts`, and `b7e3d9a4c1f2` creates
`user_events`. Their upgrades only add.

## Scheduled jobs

`PRICE_FORECAST_SCHEDULER_ENABLED=true` publishes price forecasts daily at
`PRICE_FORECAST_HOUR`; it is off by default and the same work is
`backend/scripts/publish_price_forecasts.py`. The notification jobs are
unchanged. Nothing else is scheduled: recommendations, review insights and
inventory advice are calculated when requested (review insights are cached per
set of reviews).
