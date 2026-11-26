# Module 6.9 completion report

Module 6.9 now has one inventory service. It prepares a daily demand series, loads the saved demand evaluation, forecasts the requested horizon, summarizes weekday demand, and calculates safety stock, the reorder point, the order-up-to stock, and the low-stock status. No SARIMA was refit. No table was added. Authentication and roles were not changed. PostgreSQL was not queried.

## What the service returns

Every response has `business_product_id`, `forecast_period`, `expected_units`, `reorder_point`, and `confidence`. It also returns current stock, lead time, safety stock, recommended stock, the recommended order quantity, stock status, and `model_version`.

`model_version` is `demand-sarima-v1`.

Expected units cover the forecast horizon. The reorder point covers the supplier lead time plus safety stock. Recommended stock covers the lead time plus the planning period, which is the review interval. The recommended order quantity is the gap from current stock and on-order units up to that target. It is not the reorder point and it is not an economic order quantity.

The operational forecast is the historical mean of the product's own daily series. On the saved 30-day test, that mean has MAE 2.726003 and the selected SARIMA has MAE 2.728412, so the reorder point uses the mean. The SARIMA file is loaded when the request names a trained synthetic product, and its 30-day sum is returned separately as `saved_model_expected_units`. A VEXTRO product's sales are never passed through another product's pickle.

## Confidence

```text
confidence = round(clip(1 - method_MAE / naive_MAE, 0, 1), 6)
```

`method_MAE` and `naive_MAE` are read from `evaluation.json` for the requested horizon. For the historical mean at 30 days they are 2.726003 and 3.520667. The result is 0.225714. The naive forecast is the last observed value, repeated. sMAPE is not the base: a zero-demand day with a forecast near the mean contributes about 200 to sMAPE, which is why that percentage stays near 109 while the unit error is about 2.7. The score is the saved test comparison. It is not a probability, not a fill rate, and it is not recalculated from the sales in the request. The scope field is `method_proof_test_window`.

## Sample produced by the service

`business_product_id` 101 is the id in `samples/inventory_request.json`. It was not read from PostgreSQL. The demand series is the prepared synthetic panel for Wireless Earbuds, `P00001`: 1,825 days from 2020-01-01 through 2024-12-29, 1,177 observed days, 648 zero days, and 5,664 units. Current stock 8 and a lead time of 7 days are request inputs, not inventory records. The planning period is 7 days and the service level is 95%, so the Z-score is 1.644854.

The saved model was loaded. Its name is `sarima_(1, 0, 1)x(1, 0, 0, 7)_trend_c`. Its 30-day sum is 93.087931. The response uses the historical mean for expected units and for the reorder point. The forecast-based reorder point, 36.536906, is kept beside it. Weekday means run from 2.942529 on Friday to 3.333333 on Wednesday, a range of 0.390804. No holiday calendar is joined.

```json
{
  "business_product_id": 101,
  "forecast_period": "next_30_days",
  "expected_units": 93.106849,
  "reorder_point": 36.561242,
  "confidence": 0.225714,
  "current_stock": 8.0,
  "lead_time_days": 7.0,
  "safety_stock": 14.836311,
  "recommended_stock": 64.431575,
  "recommended_order_quantity": 56.431575,
  "stock_status": "below_reorder_point",
  "model_version": "demand-sarima-v1"
}
```

The reorder point is 21.724932 units of lead-time demand plus safety stock of 14.836311. Stock of 8 is below that point, so `low_stock` is true. The order quantity, 56.431575, is the amount needed to reach recommended stock of 64.431575. The full response, including the confidence inputs and the weekday means, is `ml/demand_forecasting/samples/inventory_response.json`.

The separate worked example in `INVENTORY.md`, where 10 units a day and a lead time of 5 days produce a reorder point of 65, checks the formula. It is not this sample.

## Routes

`GET /api/v1/sme/organizations/{organization_id}/products/{product_id}/inventory-advice` requires an SME access token, the same `sme_only` dependency as the other SME product routes. The user id comes from the token. The product is loaded with the existing organization check, so another organization's product returns 404. Stock comes from `business_products.stock_level` unless the query supplies `current_stock`. `lead_time_days` is required. The route reads `sales_records` through the product's organization imports. It does not write `reorder_level`. A product with no sales returns 422. A missing token returns 401. An account without the SME role returns 403.

`POST /api/v1/internal/ml/inventory/infer` requires `X-Ingestion-Key`. The sales, the daily series, or one `trained_product_id` is in the body. It does not open the database. Supplying sales together with a trained product id returns 422. A product id such as `../P00001` is rejected. The saved SARIMA cannot be selected for a series that is not a trained product.

Both routes are registered in `backend/app/main.py`.

## Database

The live database was not queried. This workspace has no `backend/.env`, and no password was recovered. The sales statement was compiled in the unit test. It reads `sales_records` and `sales_imports` and filters on `organization_id` and `business_product_id`. It does not mention `reorder_level` or a lead time, and it is not an insert.

`business_products.stock_level` and `business_products.reorder_level` already exist. There is no lead-time, service-level, on-order, or supplier column. The proposed columns are in `demand_forecasting/PROPOSED_INVENTORY_FIELDS.md`. No migration was added.

## Tests

`ml/tests/test_inventory.py` and `ml/tests/test_smart_inventory.py` were run together: 26 passed. The service tests cover same-day summation, a gap treated as zero only inside the product's own window, high demand, a sudden increase, zero demand, a long lead time, low stock, missing stock, missing lead time, a negative quantity, refusal to apply the saved model to another product's sales, the SME role check, a missing product, a missing ingestion key, and the saved sample. The full application was not imported, and the route tests override the database dependency.

The illustrative values 100, 65, and 0.85 are not returned. The measured sample is 93.106849 units, a reorder point of 36.561242, and confidence 0.225714.
