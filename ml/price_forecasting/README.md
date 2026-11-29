# Price forecast inference

This service applies the saved ARIMA model to a history of observed prices.
It is the inference step for module 6.4. Training remains in
`ml/notebooks/05_arima_price_forecast.ipynb`.

## Endpoint

The public forecast read already exists:

`GET /api/v1/products/{product_id}/forecast`

Publishing a forecast already exists and still requires `X-Ingestion-Key`:

`POST /api/v1/internal/ml/price-forecasts`

Inference was added on that same internal router. It does not write to the
database:

`POST /api/v1/internal/ml/price-forecasts/infer`

Header: `X-Ingestion-Key: <configured ingestion key>`

## Request

Send the canonical product id, the currency of the supplied prices, and the
observed history. Omit a day that was not captured. Do not copy the previous
price into a gap.

At least 40 observed prices are required. That is the same minimum used by
the ARIMA rolling-origin check. `horizon_days` is 1 to 90 and defaults to 14.

The full request built from the Tesco training file is
`samples/inference_request.json`. `product_id` 101 in that file is only the
caller-supplied id. The prices are the real Tesco 300g training observations.

## Response

The decision fields are:

| Field | Meaning |
|---|---|
| `product_id` | The id from the request. The service does not look up the database. |
| `current_price` | The last observed price. |
| `forecast_price` | The last price in the horizon. |
| `trend` | `increasing`, `decreasing`, or `stable`. |
| `confidence` | Hold-out score documented below. |
| `model_version` | `price-arima-v1` from the saved model. |

`samples/inference_response.json` is the response for the Tesco training
history. The forecast is £5.40, the trend is `stable`, and the confidence is
`0.8571`.

A move is stable when the forecast finishes within 2% of the current price,
including the boundary. The percentage change is
`(forecast_price - current_price) / current_price * 100`.

The saved model is ARIMA(0, 1, 0) with no constant. Every horizon step is the
last observed price, so this model version classifies the expected move as
stable. A request whose prices are falling still receives the last price, not
a projected further fall.

`confidence_label` is the `low`, `medium`, or `high` value required by the
existing `price_forecasts` table. Use that label, not the decimal, in
`POST /api/v1/internal/ml/price-forecasts`.

## Confidence

```text
confidence = round(clip(1 - holdout_sMAPE / 100, 0, 1), 4)
```

`holdout_sMAPE` is read from
`ml/artifacts/price_arima/evaluation.json`. For `price-arima-v1` it is
14.285714285714294, so the confidence is 0.8571.

This number describes that saved chronological test. It is not a probability,
it is not drawn again for each product, and it is not a Daraz or PriceOye
result. On that test, ARIMA matched the naive last-price forecast.

The label is `low` when the hold-out has fewer than 40 observations or the
score is below 0.60. This test has 14 observations, so the label is `low`
even though the decimal score is 0.8571. A score of at least 0.80 with at
least 40 test observations would be `high`. A score of at least 0.60 with
that same test length would be `medium`.

## Anomalies

The response includes unusual moves in the supplied history. The detector is
the causal modified z-score on percent changes. A large decrease is labeled a
sudden-discount candidate and `treated_as_data_error` is false.

## How new observations are forecast

1. Append a newly captured price to that product's observed history.
2. Call `POST /api/v1/internal/ml/price-forecasts/infer` with the whole
   observed history.
3. The service refits ARIMA(0, 1, 0) with no constant on that history.
4. It does not reuse the Tesco forecast path, and it does not fill gaps.

The numeric confidence stays the saved hold-out score until the model is
retrained and the evaluation file is replaced.

## How to retrain

Retraining is a notebook job, not an API request.

1. Keep one row per captured price. Leave days with no capture out of the
   series. Do not fill them.
2. Sort by date. Put the last 14 observed prices in the test set and the
   earlier prices in the training set. The training set needs at least 40
   prices.
3. Run the stationarity check and the AIC search on the training prices only.
4. Fit the selected order on the training prices only.
5. Score the untouched test with MAE, RMSE, MAPE, and sMAPE. Score the naive
   last-price forecast on the same dates.
6. Save a new `model_version`, the pickle, `model_config.json`, and
   `evaluation.json`. The inference service reads those files. The confidence
   changes only when the new sMAPE is saved.
7. Keep the previous version if the new model does not beat the naive
   forecast on that test. The current ARIMA does not beat it.
8. Publish through the existing
   `POST /api/v1/internal/ml/price-forecasts` route. Its `confidence` field
   is `confidence_label`. Its `product_variant_id` must be a real variant.

The LSTM notebook is an experiment on 89 days. It is not loaded by this
service. A later LSTM can replace ARIMA only after a longer history and a
better result than the naive forecast on the same chronological test.
