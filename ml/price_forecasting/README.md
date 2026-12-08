# Price forecasting (module 6.4)

## What runs

| File | Purpose |
|---|---|
| `series.py` | Daily series: cheapest price per day, gaps of up to 3 days filled |
| `forecasters.py` | Last price (naive), moving average, same day last week, drift, exponential smoothing, ARIMA (order by AIC) |
| `lstm.py` | One LSTM trained across many products on `log(price / last price)` |
| `engine.py` | Backtests every model, picks one, forecasts with an 80% range |
| `inference.py` | `POST /api/v1/internal/ml/price-forecasts/infer` (no database writes) |
| `benchmark.py` | Trains the LSTM and benchmarks every model on real retail data |
| `anomaly.py`, `best_value.py`, `trend.py` | Unusual moves and offer scores |

## How a model is chosen

Forecast origins near the end of each series are split in time. Earlier ones
choose the model, later ones report its error; their target days never
overlap, and a model only sees prices before its origin. A model replaces
"the price stays the same" only if its validation error is at least 5% lower
and the gain holds in at least 95% of bootstrap resamples. Otherwise the last
price is published and labelled **baseline**: online prices move in rare
steps, and a model that cannot beat the last price must not pretend to.

## Publishing

```powershell
python scripts/publish_price_forecasts.py --dry-run
```

from `backend/` (drop `--dry-run` to write). A variant needs 28 days of
recent history for a 7-day forecast, 56 for 14 days and 120 for 30. Demo and
seeded prices are used only with `--include-test-data` and are disclosed on
the forecast. `PRICE_FORECAST_SCHEDULER_ENABLED=true` runs it daily.

The product page reads `GET /api/v1/products/{id}/forecast` (expired
forecasts are not shown) and `GET /api/v1/products/{id}/price-insights`.

## Retraining the LSTM

```powershell
python -m price_forecasting.benchmark --data <online_retail_ii.csv.gz>
```

from `ml/`. Data: UCI Online Retail II (CC BY 4.0), UK retail prices, not
Pakistani marketplace data. Results are written to
`ml/artifacts/price_forecasting/benchmark_online_retail_ii.json`.

`ml/artifacts/price_arima/` is the earlier notebook model (ARIMA(0,1,0) on one
Tesco product). It is kept for reference and no longer used to forecast.
