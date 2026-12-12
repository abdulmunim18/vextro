# Module 6.9: Smart Inventory and Demand Forecasting

Completion report, 8 December 2026. All numbers come from `python -m demand_forecasting.benchmark` (saved in `ml/artifacts/demand_forecasting/engine_benchmark.json`) or from tests run on this branch.

## What changed

- **Forecast engine** (`engine.py`, version `demand-engine-v2`). The SME screens (inventory advice, dashboard demand forecast, reorder list) now forecast each product from its own daily sales with a combined forecast: the average of the 28-day average, the weekday averages and exponential smoothing. Before, they used the all-history average (the dashboard spread it by weekday).
- **Safety stock** now covers the forecast's own past error, measured on 7-day totals, instead of the standard deviation of daily sales.
- **Evidence per product.** The API returns the method, its MAE, RMSE and WAPE on that product's past windows next to "same weekday last week" and the 28-day average, the daily forecast, and warnings (long run without sales, newest sale older than 14 days, under 8 weeks of history). The UI shows them.
- **Reorder list.** Days of cover follow the forecast, not the all-time average.
- **Per-product method choice** among 10 methods (last week, 28-day average, all-history average, weekday averages, exponential smoothing, combined, Croston, calendar, Holt-Winters, SARIMA) is implemented but switched off (`engine_policy.json`, margin 1.0), because it did not forecast better.
- Nothing is trained or stored for this module: forecasts are computed per request (about 10-20 ms per product for two years of sales).

## Sales data handling

Existing behaviour on `main`, covered by its sales tests: SKUs are matched case-insensitively inside one organization; rows an earlier import already saved are skipped and reported; identical sales within one file are kept; sales dated in the future are not used. Quantities on the same day are summed. A day without a sale between the first and last sale counts as zero demand.

## Evaluation

**Data.** UCI Online Retail II, a UK gift retailer, 1 December 2009 to 9 December 2011: 1,067,371 invoice lines. Cancellations and non-product codes are removed. 150 products (seed 42) were drawn from the 1,904 with at least a year of history and 30 selling days in the year before the test period. 67% of their product-days have no sale.

**Split.** 14-day windows in time order: six validation windows (late June to mid September 2011), then six test windows (mid September to 9 December 2011). Every forecast uses only the days before its window. The policy was chosen on validation only.

**A caution about the test period.** The first benchmark run showed that choosing a method per product did not beat the combined forecast on test. I then added the "no per-product choice" option and the weekly safety rule, and the pooled-WAPE and stock trade-off reports. Both choices were made on validation numbers, but the options themselves were added after seeing test results, so the test period is not fully untouched.

### Forecast accuracy (test windows)

| Method | MAE | RMSE | Daily WAPE % | 14-day total WAPE % | Median product: total error / last week's |
|---|---|---|---|---|---|
| **Combined (served)** | 9.79 | 46.58 | 110.8 | 65.6 | 0.84 |
| Same weekday last week (baseline) | 10.98 | 57.09 | 124.1 | 76.1 | 1.00 |
| 28-day average (baseline) | 10.11 | 47.10 | 114.3 | 69.2 | 0.85 |
| All-history average (previous method) | 10.43 | 47.86 | 117.9 | 76.4 | 0.92 |
| Weekday averages | 9.80 | 48.25 | 110.8 | 65.8 | 0.84 |
| Exponential smoothing | 10.15 | 46.77 | 114.8 | 66.6 | 0.84 |
| Holt-Winters | 9.59 | 46.28 | 108.5 | 65.0 | 0.83 |
| SARIMA | 9.65 | 46.63 | 109.1 | 63.7 | 0.87 |
| Croston | 10.03 | 46.98 | 113.5 | 67.0 | 0.81 |
| Calendar model (UK dates) | 13.74 | 63.01 | 155.4 | 114.8 | 0.98 |
| Per-product choice, margin 0 | 9.99 | 49.94 | 112.9 | 67.5 | 0.90 |

Validation windows: combined 7.36 / 31.93 / 123.6 / 64.9 / 0.76; last week 8.80 / 46.18 / 147.7 / 86.6 / 1.00; 28-day average 7.49 / 32.31 / 125.7 / 66.8 / 0.79.

What this supports:

- The served forecast beats both baselines on MAE, RMSE and WAPE, on validation and on test.
- Pooled 14-day-total WAPE on test, served minus baseline (95% interval, resampling products): last week −10.6 points [−18.2, −4.7]; 28-day average −3.6 [−5.7, −1.9]; all-history average −10.8 [−24.3, 2.9], which is not conclusive.
- Per product, 72% do better than last week and 65% better than the 28-day average. The *mean* of the per-product ratios is not significantly different from either (a few products with tiny baseline errors dominate it).
- Holt-Winters and SARIMA are slightly better than the served forecast on some test numbers. They were not better on validation (median ratio 0.83 and 0.77 against 0.76), so switching on test results would be choosing after the fact.
- **The forecasts are rough.** Daily WAPE above 100% is true of every method here: this retailer's daily sales are mostly zeros with occasional large orders. Even 14-day totals are off by about two thirds of the units sold.

### Calendar, Ramadan, Eid and weather

- Calendar flags (UK bank holidays and Christmas shopping), against the same model without them, in 14-day-total WAPE points: validation −0.5 [−0.9, −0.1], test **+45.7 [26.1, 63.6]** (much worse). Validation contains no Christmas days. The calendar is therefore not used.
- Ramadan and Eid (`events.py` has Pakistan's approximate dates) **cannot be measured**: there is no Pakistani sales history.
- **Weather is not used: it made forecasts worse.** London daily maximum temperature and rainfall (Open-Meteo ERA5, CC BY 4.0) were added to the served forecast as a correction fitted on each product's previous year. 14-day-total WAPE, same 150 products: validation 64.9 without, 68.6 with the weather expected at order time (+3.7 points, 95% interval 1.2 to 7.0); test 65.6 without, 68.0 with (+2.4, −0.4 to 6.6). Even with the weather that really followed, which nobody has when ordering, it was worse (validation +2.2, test +1.5). This is one simple method on one UK gift retailer; weather-sensitive goods in Pakistan may behave differently and cannot be tested without their sales.

### Reorder points: stock simulation

Weekly review, 7-day lead time, unmet demand lost, ordering up to the same target the app recommends. The previous rule is the all-history average and standard deviation. At the app's default service level of 95%:

| Rule | Validation: fill rate | days short | median days of stock | Test: fill rate | days short | median days of stock |
|---|---|---|---|---|---|---|
| Previous | 90.6% | 1.3% | 32.0 | 75.2% | 3.0% | 31.6 |
| **New (weekly errors, served)** | 83.7% | 3.0% | 15.5 | 79.2% | 3.6% | 19.0 |
| New (daily errors) | 83.1% | 3.2% | 13.9 | 77.9% | 4.0% | 16.5 |

Fill rate against stock held, asking each rule for different service levels:

| Service level | Validation: previous | Validation: new | Test: previous | Test: new |
|---|---|---|---|---|
| 80% | 84.0% at 20.6 days | 77.0% at 10.6 | 68.1% at 20.0 | 74.5% at 12.9 |
| 90% | 88.1% at 26.7 | 81.0% at 13.5 | 72.4% at 26.1 | 77.3% at 16.2 |
| 95% | 90.6% at 32.0 | 83.7% at 15.5 | 75.2% at 31.6 | 79.2% at 19.0 |
| 99% | 93.7% at 41.9 | 86.8% at 19.4 | 79.6% at 41.6 | 82.0% at 23.5 |
| 99.9% | 95.8% at 52.9 | 89.1% at 23.4 | 83.2% at 52.2 | 84.4% at 28.7 |

- **With similar stock the new rule serves more demand**, in both periods.
- **With the same service-level setting it holds about half the stock.** On the validation period that meant running short more often than before (3.0% of days against 1.3%). A shop that prefers fewer stockouts should raise the service level.
- Neither rule reaches a 95% fill rate. The app's service level is the chance of no stockout in a replenishment cycle, not a fill rate; choosing the safety rule by fill rate was a proxy.
- The simulation measures the error spread once before each period; the app measures it again on every request.

## Integration

- `GET /api/v1/sme/organizations/{id}/products/{id}/inventory-advice` (SME token, organization-scoped), the SME dashboard demand forecast and reorder recommendations use the engine. The internal `POST /api/v1/internal/ml/inventory/infer` accepts `forecast_method: "auto"`; its previous methods still work.
- UI: the inventory advice card shows the forecast method, its measured error against both baselines, and the data warnings. "Confidence" is replaced by "Error below last week".
- Database: **no migration for this module.** It reads `sales_records`, `sales_imports` and `business_products`, and writes nothing.

## Not done, and why

- Calendar and weather features give no proven gain (above), so they are not part of the forecast.
- No evaluation on VEXTRO SME sales: only seeded demo data exists. Re-run the comparison once shops have about a year of real sales.
- Sales on out-of-stock days understate demand; there is no daily stock history.
- No supplier lead-time column and no order or holding costs, so lead time is typed in by the user and there is no economic order quantity.

## Run it again

From `ml/`, with `VEXTRO_ML_DATA` pointing to the folder that holds `online_retail_ii/online_retail_ii.csv.gz` (and `weather/weather_london_2009-12-01_2011-12-09.csv` for the weather test; about 12 minutes on this machine):

```
python -m demand_forecasting.benchmark
python -m pytest tests/test_demand_engine.py tests/test_demand_weather.py tests/test_smart_inventory.py tests/test_inventory.py
```

The older SARIMA method proof (`demand-sarima-v1`, `FORECAST.md`, `INVENTORY.md`) is unchanged and still loads only for its own synthetic products.
