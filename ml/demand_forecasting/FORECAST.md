# Module 6.9 demand forecast

The model was fit. The numbers below come from `ml/artifacts/demand_forecasting/forecast/evaluation.json`. `ml/notebooks/15_demand_forecast.ipynb` calls `run_demand_forecast` and was executed locally; that execution took 296.563 seconds. The command `python -m demand_forecasting.forecast` calls the same function. The notebook's first cell contains the Colab download, and it uses the local file when it is not running on Colab.

The series is the synthetic rohiteng Amazon sales panel prepared in `PREPARATION.md`. It is not a VEXTRO organization, not a Daraz or PriceOye history, and not a Pakistan SME stock series. Demand is in units. The file has no currency column.

## What was saved

| File | Contents |
|---|---|
| `artifacts/demand_forecasting/forecast/model_configuration.json` | Selected order, trend, and the 50 sets of coefficients |
| `artifacts/demand_forecasting/forecast/evaluation.json` | Validation search and test metrics |
| `artifacts/demand_forecasting/forecast/forecasts.csv` | 22,500 forecast rows |
| `artifacts/demand_forecasting/forecast/product_metrics.csv` | Per-product errors |
| `artifacts/demand_forecasting/forecast/models/*.pkl` | One saved SARIMA per product, 50 files, all converged |
| `figures/demand_forecast_*.png` | Validation score, test comparison, actual against forecast, forward forecast, trend, weekday means, residuals |

`forecasts.csv` has three windows. `validation` is the search window. `test` is the scored window. `forward` continues after each product's last observed day and has no actuals. The test metrics come from the fit that stopped on 2024-03-30. The saved pickle is a later fit through the last observed day, used only for the forward forecast.

## SARIMA components

The selected specification is SARIMA(1, 0, 1)(1, 0, 0, 7) with a constant level.

| Component | Symbol | Selected value | Meaning |
|---|---|---:|---|
| Autoregressive | p | 1 | Current demand depends on the previous day of demand. |
| Differencing | d | 0 | The level is modeled directly. The series is not replaced by its day-to-day change. |
| Moving average | q | 1 | Current demand depends on the previous one-step forecast error. |
| Seasonal autoregressive | P | 1 | Current demand depends on demand seven days earlier. |
| Seasonal differencing | D | 0 | The series is not replaced by its change from one week earlier. |
| Seasonal moving average | Q | 0 | No seasonal forecast-error term is included. |
| Seasonal period | s | 7 | The seasonal lag is one week. |

A yearly SARIMA period of 365 was not fit. The prepared market series has lag-365 autocorrelation 0.02268. The yearly comparison is the seasonal naive baseline, which repeats the value from 365 days earlier.

For Wireless Earbuds (`P00001`), the saved coefficients are intercept 5.244007, autoregressive lag 1 = -0.683992, moving-average lag 1 = 0.661465, seasonal autoregressive lag 7 = -0.003339, and innovation variance 11.604151. Across the 50 products the seasonal autoregressive coefficient runs from -0.060179 to 0.048136, with median -0.004041.

## How the order was chosen

Every candidate was fit on dates through 2023-06-30 and scored on the next days, which start on 2023-07-01. The selection score is the mean, across the 50 products, of the mean of the 7-day, 14-day, and 30-day MAE. All 50 products were scored for every candidate. None failed.

The nonseasonal candidates use autoregressive and moving-average orders of 0 or 1, and differencing of 0 or 1. A model with no differencing includes a constant. A differenced model is fit both without drift and with a constant drift. The best nonseasonal specification was (1, 0, 1) with a constant, validation score 2.844652. Weekly seasonal terms were then added to that specification:

| Candidate | Validation score | MAE at 7, 14, and 30 days |
|---|---:|---|
| (1, 0, 1)(1, 0, 0, 7) with a constant | 2.844208 | 2.969109, 2.816577, 2.746939 |
| (1, 0, 1)(0, 0, 1, 7) with a constant | 2.844421 | 2.969391, 2.81686, 2.747013 |
| (1, 0, 1) with a constant and no seasonal terms | 2.844652 | 2.969699, 2.817072, 2.747184 |
| Historical mean | 2.845404 | 2.970949, 2.81758, 2.747682 |
| Seasonal naive, 365 days | 3.628762 | 3.768571, 3.545714, 3.572 |
| Seasonal difference, period 7 | 3.730835 | 3.885764, 3.703973, 3.602769 |
| Seasonal naive, 7 days | 3.741048 | 3.905714, 3.711429, 3.606 |
| Naive last value, and the random walk (0, 1, 0) | 4.025111 | 4.24, 3.98, 3.855333 |

The full ranking is in `evaluation.json`. The historical mean and SARIMA(0, 0, 0) with a constant are the same forecast, and they received the same score.

After that choice, the mean absolute training residual autocorrelation at lag 2 was 0.013254. The predeclared gate adds one more autoregressive term only when that value exceeds 0.1. It was not added. The test window was not used to choose the order.

The validation margin over the historical mean is 0.001196 units of MAE.

## External signals

SARIMAX was not fit. `sarimax_fit` is false.

The sales file has no temperature, rainfall, holiday, or promotion column. Discount, tax, shipping cost, unit price, and total amount are present, and they describe the observed order. Their future values are not known on the forecast date, so they are not regressors for a future horizon. The inspection found 20 cities and a minimum of 5 countries in each city, so a weather or holiday series has no single place to join. The weekly cycle was tested inside SARIMA and with the seasonal naive baselines.

## Test comparison

The published models were refit on train and validation, through 2024-03-30, and scored from 2024-03-31. The requested horizons are the first 7, 14, and 30 days of the test window. The test split continues through 2024-12-29, so 244 later test days are not part of these scores. Each number pools the 50 products. A horizon of 30 days is 1,500 product-days. Negative raw forecasts on that window: 0.

| Model | 7-day MAE | 7-day RMSE | 14-day MAE | 14-day RMSE | 30-day MAE | 30-day RMSE |
|---|---:|---:|---:|---:|---:|---:|
| Naive last value | 3.514286 | 4.584446 | 3.482857 | 4.510622 | 3.520667 | 4.53174 |
| Historical mean | 2.929397 | 3.667878 | 2.81975 | 3.475932 | 2.726003 | 3.363913 |
| Seasonal naive, 7 days | 3.685714 | 4.935006 | 3.611429 | 4.799107 | 3.676 | 4.89544 |
| Seasonal naive, 365 days | 3.877143 | 5.195877 | 3.711429 | 4.962718 | 3.600667 | 4.780028 |
| SARIMA(1, 0, 1)(1, 0, 0, 7) | 2.93578 | 3.668953 | 2.82469 | 3.476782 | 2.728412 | 3.363525 |

On this test window the historical mean is slightly ahead of the selected SARIMA: by 0.006383, 0.00494, and 0.002409 MAE at 7, 14, and 30 days. The validation rule still selects the SARIMA, and the saved model is that SARIMA. The test result says the weekly term did not produce a useful gain over the mean. Both beat the last-value naive forecast and both seasonal naive forecasts.

MAPE is computed only on days with actual demand above zero, because a zero actual makes the percentage undefined. At 30 days, the zero-actual share is 0.366667. On the positive days the MAPE is 57.562403 for the mean and 57.595063 for the SARIMA. Those percentages are large because a typical positive day is a small integer and the absolute error is about 2.7 units. sMAPE uses every day, including zeros. Its 30-day values are 108.809197 for the mean and 108.790414 for the SARIMA. A day with actual 0 and forecast near 3 contributes 200 to sMAPE, which is why sMAPE stays near 109 while MAE is 2.7. MAE and RMSE are the measures that match the unit being forecast.

The same forecasts summed across products give a market MAE. At 30 days that is 18.195506 for the mean and 18.154466 for the SARIMA. At 7 days the yearly seasonal naive has market MAE 21.285714, lower than the SARIMA's 24.630184, while its product-level MAE is worse. That is one summed path in which product errors cancel. It was not used to change the model.

## Forward forecast

The saved model forecasts past the sample. For Wireless Earbuds the last observed day is 2024-12-29, and the last observed demand on the test origin used above, 2024-03-30, was 0. That is why the naive line in the actual-versus-forecast chart sits at 0 for this product: a last-value forecast repeats that 0.

The SARIMA point forecast for the next seven days is:

| Date | Forecast | Rounded units | 80% interval |
|---|---:|---:|---|
| 2024-12-30 | 3.031112 | 3 | -1.334476 to 7.396700 |
| 2024-12-31 | 3.161613 | 3 | -1.205083 to 7.528309 |
| 2025-01-01 | 3.068130 | 3 | -1.299084 to 7.435344 |
| 2025-01-02 | 3.136293 | 3 | -1.231164 to 7.503749 |
| 2025-01-03 | 3.075431 | 3 | -1.292139 to 7.443001 |
| 2025-01-04 | 3.124447 | 3 | -1.243176 to 7.492069 |
| 2025-01-05 | 3.103570 | 3 | -1.264078 to 7.471217 |

The 7-day sum is 21.700595, the 14-day sum is 43.429452, and the 30-day sum is 93.087931. The historical-mean forecast for the same product is 3.103562 each day, and its 30-day sum is 93.106849. Each of the 30 SARIMA days rounds to 3 units. The 80% interval is about 8.7 units wide and includes negative values. The point forecast is clipped at zero for the scored `forecast` column; this product's raw point forecast did not go negative. The interval is the unclipped model interval.

`forecast_saved_model(path, horizon)` reads one pickle and returns the next `horizon` days. The evaluation horizons are 7, 14, and 30.

## What the charts show

The charts use Wireless Earbuds for the single-product views and all 50 products for the score charts.

The validation bar chart ranks the candidates by the score above. The test bar chart shows the five published models at 7, 14, and 30 days. The actual-versus-forecast chart covers 2024-03-31 through 2024-04-29: actual demand jumps between 0 and about 12, while the SARIMA and the historical mean stay near 3. The forward chart continues that level, with the 80% band. The trend chart shows the daily series and a trailing 30-day mean that stays near 3 from 2020 through 2024, with the forecast continuing that level. The weekday chart shows actual and fitted means between about 2.9 and 3.4 units, with no day standing apart. The residual chart is the train-plus-validation fit. The residual mean is 0.000097. Residual autocorrelation is 0.004543 at lag 1, 0.021733 at lag 2, -0.000014 at lag 7, and -0.002075 at lag 30.

## How to run it

From `ml`:

```text
python -m demand_forecasting.forecast
```

The checks in `ml/tests/test_demand_forecast.py` cover the naive and seasonal-naive rules, the percentage-error definitions, the rule that a validation forecast does not change when later actuals change, and the saved 50-product result.

The inventory calculation that uses this forecast is described in `demand_forecasting/INVENTORY.md`.
