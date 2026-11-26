# VEXTRO Machine Learning Workspace

This workspace contains the independent AI and machine-learning modules used by the FastAPI backend.

## Module Ownership

### AI/ML Member

- 6.4 AI Price Intelligence and Forecasting
- 6.5 NLP Sentiment and Review Analytics
- 6.6 AI-Powered Personalization Engine
- 6.9 Smart Inventory and Demand Forecasting

### Data Engineering Member

- 6.10 Fake Review and Trust Verification

## Structure

- `price_forecasting` ù ARIMA and optional LSTM forecasting
- `sentiment` ù Sentiment, aspect analysis and summaries
- `personalization` ù Catalog inspection, TF-IDF content recommendations, collaborative filtering, and a hybrid of the two on public ratings. Cold-start handling and the held-out ranking metrics are in `personalization/COLD_START_AND_EVALUATION.md`. The integrated ranker is `personalization/service.py`, exposed as `GET /api/v1/recommendations` for the authenticated consumer and `POST /api/v1/internal/ml/recommendations/infer` for a supplied catalog. Cell-phone content examples use a public catalog and labeled synthetic users. The rating model and the hybrid use Amazon luxury-beauty ratings, not VEXTRO.
- `demand_forecasting` ù Daily-demand preparation, a validated SARIMA forecast, and the smart-inventory service for the synthetic rohiteng Amazon sales file. Stock and lead time stay inputs because the file and the product model have no lead time. The service is `demand_forecasting/service.py`. The sample and the completion report are `demand_forecasting/samples/` and `demand_forecasting/MODULE_6_9_COMPLETION.md`.
- `trust_verification` ù Fake-review risk and seller trust
- `shared` ù Common preprocessing and the process-local model cache in `shared/model_cache.py`. The four assigned modules and their routes are described in `INTEGRATION.md`.
- `datasets` ù Local sample datasets; do not commit sensitive or very large files
- `artifacts` ù Generated model artifacts; large files should not be committed
- `tests` ù Model, preprocessing and inference tests

## Required Output for Every Module

- Training or baseline script
- Inference function or API-ready service
- Sample input and output
- Evaluation metrics
- Tests
- Error handling
- Model limitations
- Short usage instructions
