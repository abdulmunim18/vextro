# Module integration

Modules 6.4, 6.5, 6.6, and 6.9 are called from the existing FastAPI application. They use the existing access token, SME role check, and ingestion key. They do not open a second database session style, and they do not add a table. PostgreSQL was not queried for this audit. The React application was not started.

## Where the code sits

| Module | Service | Route module | Artifacts |
|---|---|---|---|
| 6.4 Price | `ml/price_forecasting/inference.py` | `backend/app/api/routes/forecast_integration.py` and `price_intelligence.py` | `ml/artifacts/price_arima/` |
| 6.5 Sentiment | `ml/sentiment/service.py` and `ml/sentiment/models.py` | `backend/app/api/routes/review_nlp.py` | `ml/artifacts/sentiment_bert/fine_tuned/` and `ml/artifacts/sentiment_summary/` |
| 6.6 Personalization | `ml/personalization/service.py` | `backend/app/api/routes/recommendations.py` | `ml/artifacts/personalization/` |
| 6.9 Inventory | `ml/demand_forecasting/service.py` | `backend/app/api/routes/smart_inventory.py` | `ml/artifacts/demand_forecasting/` |

`ml/shared/model_cache.py` keeps a loaded artifact until its file size or modification time changes. A missing file is not cached. The price pickle, the demand configuration, the 30-day saved demand forecast, the sentiment checkpoint, and the collaborative model each load once per process.

## Routes

| Method and path | Who can call it | Contract fields |
|---|---|---|
| `POST /api/v1/internal/ml/price-forecasts/infer` | `X-Ingestion-Key` | `product_id`, `current_price`, `forecast_price`, `trend`, `confidence`, `model_version` |
| `GET /api/v1/products/{product_id}/forecast` | Consumer access token | Published forecast. `confidence` here is `low`, `medium`, or `high` because that is what `price_forecasts` stores |
| `POST /api/v1/internal/ml/price-forecasts` | `X-Ingestion-Key` | Writes one published forecast into `price_forecasts` |
| `POST /api/v1/internal/ml/review-insights/infer` | `X-Ingestion-Key` | `product_id`, `overall_sentiment`, `percentages`, `aspects`, `summary` |
| `GET /api/v1/recommendations` | Consumer access token. The user id is the token subject | `user_id`, `product_ids`, `scores`, `reason`, `model_version` |
| `POST /api/v1/internal/ml/recommendations/infer` | `X-Ingestion-Key` | Same five recommendation fields. The catalog is in the request |
| `GET /api/v1/sme/organizations/{organization_id}/products/{product_id}/inventory-advice` | SME access token and the existing organization check | `business_product_id`, `forecast_period`, `expected_units`, `reorder_point`, `confidence` |
| `POST /api/v1/internal/ml/inventory/infer` | `X-Ingestion-Key` | Same inventory fields. Sales or one trained synthetic product id are in the request |

Authentication and roles were not rebuilt. A rejected request is logged with `logging.getLogger(__name__)` and returned as 401, 403, or 422. An unexpected database error is left as a 500. It is not replaced with a forecast or a ranking.

## What is read, calculated, and stored

Price inference reads the prices in the request and the saved ARIMA metadata. The public forecast read uses `price_forecasts` when a forecast has been published. Publishing is the only prediction write, and it uses the existing table.

Review inference reads the reviews in the request. It does not read or write `raw_reviews`.

Recommendations for a signed-in consumer read `canonical_products`, `categories`, `brands`, `product_variants`, and `product_listings`. There is still no account-interaction table, so an account with no stated context is a cold start. The infer route uses the catalog in the request. Nothing is written.

Inventory advice for an SME reads `business_products.stock_level`, `business_products.reorder_level`, and `sales_records` for that organization. `reorder_level` is not updated. Lead time stays on the request. The proposed columns are in `ml/demand_forecasting/PROPOSED_INVENTORY_FIELDS.md`. No migration was added.

The synthetic Amazon, Tesco, and beauty artifacts are method proofs. Their ids are not written into VEXTRO product rows.

## Checks

`tests/test_module_integration.py` covers a valid response for each contract, a missing product id, a missing or blank user id, an empty review list, a user with no activity, fewer than 40 prices, a product with no sales, invalid numbers, a missing model directory, a repeated load that does not unpickle the price model again, and a database error that stays a 500.

That file was run with the price, review-contract, recommendation, and inventory service tests: 52 passed. The React app was not opened.

## Still separate from the pages

`frontend/src/services/catalogService.js` requests `GET /products/{productId}/forecast`, and `PriceForecastCard` renders that published forecast. This audit did not click through that page.

The frontend has no call to review insights, `GET /api/v1/recommendations`, or inventory advice. Those three services are available on the API and are not shown in the React application.
