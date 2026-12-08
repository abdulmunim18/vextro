# Module 6.4 completion report: price intelligence and forecasting

## What was wrong

The application forecast with an ARIMA(0,1,0) model fitted on one Tesco
product, so every forecast repeated the last price. It covered one product and
was not tied to VEXTRO's own price history.

## What runs now

| Part | Where |
|---|---|
| Daily price series (cheapest price per day, short gaps filled) | `series.py` |
| Last price, moving average, same day last week, drift, exponential smoothing, ARIMA, one LSTM across products, ensemble | `forecasters.py`, `lstm.py` |
| Rolling-origin backtest, model selection, 80% range | `engine.py` |
| Publishing forecasts from VEXTRO's history into `price_forecasts` | `backend/app/services/price_forecast_publisher.py`, `backend/scripts/publish_price_forecasts.py` |
| Daily job (off by default: `PRICE_FORECAST_SCHEDULER_ENABLED`) | `backend/app/core/scheduler.py` |
| Product page: forecast with its errors, offer scores | `GET /api/v1/products/{id}/forecast`, `GET /api/v1/products/{id}/price-insights`, `PriceForecastCard`, `PriceValueCard` |

A model replaces "the price stays the same" only if its error on the older
backtest windows is at least 5% lower and the gain holds in at least 95% of
bootstrap resamples. The newer windows only report. Otherwise the last price is
published and labelled **baseline**. Expired forecasts are not shown.

## Data

UCI Online Retail II (CC BY 4.0), a UK retailer, Dec 2009 to Dec 2011, prices in
GBP: the most common unit price per product per day. 100 of 381 eligible
products, 365 days each. This is not Pakistani marketplace data.

The LSTM was trained on prices before 2011-03-30 only (57,416 training and
15,138 validation windows, 14 epochs, best epoch 6). The test windows start on
2011-11-27 (7 days), 2011-11-12 (14 days) and 2011-10-11 (30 days).

## Results on the test windows

MAE and RMSE are in GBP, WAPE in percent. Relative MAE divides each model's
price-scaled error by that of the last price, so cheap and expensive products
count equally (below 1 is better than the last price). "Validation" is the
relative MAE on the windows that chose the model.

### 7 days (2,100 points)

| Model | MAE | RMSE | WAPE | Relative MAE | Validation |
|---|---:|---:|---:|---:|---:|
| Last price | 0.99 | 2.19 | 27.63 | 1.000 | 1.000 |
| 7-day moving average | 1.08 | 1.80 | 30.00 | 1.053 | 1.170 |
| Same day last week | 1.12 | 2.37 | 31.03 | 1.043 | 1.100 |
| Drift | 1.17 | 2.43 | 32.59 | 1.170 | 1.170 |
| Exponential smoothing | 1.02 | 1.83 | 28.48 | 0.947 | 1.020 |
| ARIMA | 1.04 | 1.80 | 28.97 | 0.883 | 1.015 |
| **LSTM (selected)** | 1.00 | 1.91 | 27.88 | **0.770** | 0.814 |
| Ensemble | 1.02 | 1.84 | 28.34 | 0.819 | 0.901 |

### 14 days (4,200 points)

| Model | MAE | RMSE | WAPE | Relative MAE | Validation |
|---|---:|---:|---:|---:|---:|
| Last price | 1.02 | 2.22 | 29.00 | 1.000 | 1.000 |
| 7-day moving average | 1.04 | 1.78 | 29.44 | 0.891 | 1.018 |
| Same day last week | 1.06 | 2.25 | 30.23 | 0.892 | 1.018 |
| Drift | 1.32 | 2.67 | 37.61 | 1.280 | 1.332 |
| Exponential smoothing | 1.00 | 1.86 | 28.56 | 0.839 | 0.887 |
| ARIMA | 1.00 | 1.75 | 28.43 | 0.809 | 0.873 |
| **LSTM (selected)** | **0.94** | 1.90 | **26.80** | **0.655** | 0.643 |
| Ensemble | 0.96 | 1.82 | 27.42 | 0.717 | 0.734 |

### 30 days (9,000 points)

| Model | MAE | RMSE | WAPE | Relative MAE | Validation |
|---|---:|---:|---:|---:|---:|
| Last price | 0.95 | 2.08 | 28.78 | 1.000 | 1.000 |
| 7-day moving average | 0.91 | 1.69 | 27.55 | 0.974 | 0.948 |
| Same day last week | 0.89 | 2.02 | 27.03 | 0.943 | 0.953 |
| Drift | 1.30 | 2.62 | 39.29 | 1.380 | 1.459 |
| Exponential smoothing | 0.90 | 1.71 | 27.27 | 0.935 | 0.851 |
| ARIMA | 0.90 | **1.57** | 27.14 | 0.974 | 0.891 |
| **LSTM (selected)** | **0.82** | 1.70 | **24.73** | **0.746** | 0.650 |
| Ensemble | 0.85 | 1.62 | 25.59 | 0.837 | 0.745 |

What these show, and what they do not:

- The LSTM was chosen on validation at all three horizons.
- At 14 and 30 days it also has the lowest MAE and WAPE on test.
- At 7 days it is **not** better than the last price in pounds (MAE 1.00 against
  0.99); it is better only when every product counts equally (relative MAE 0.77).
- ARIMA has the lowest RMSE at 30 days.
- The 80% range held 71.0%, 72.3% and 75.7% of test prices at 7, 14 and 30
  days: it is narrower than its name says.

The selection rule was tightened (bootstrap requirement) after a first run on
simulated data; the log of the earlier rule is kept outside the repository.

## VEXTRO's own prices

On the copy of the real database used for testing, price capture stops on
25 September 2026, so the publisher published 0 forecasts and skipped 212
variants as too short or out of date. Forecasts on the demo data use seeded
(synthetic) prices, and each such forecast says so. Real forecasts need the
scraper to capture prices again for at least 28 days (7-day forecasts), 56
(14 days) or 120 (30 days).

## Tests

`ml/tests/test_price_engine.py`, `test_price_forecast_inference.py`,
`test_price_intelligence_components.py` (anomalies and offer scores) and
`backend/tests/test_price_forecast_publisher.py`, `test_price_forecast_contract.py`,
`test_price_intelligence_api.py`, `test_price_intelligence_core.py`.

## Not included

- Pakistani marketplace data for training or testing (too short).
- Sales events, stock or exchange rates as inputs.
