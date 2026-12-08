# VEXTRO Member 3: Completion Report (6.4, 6.5, 6.6, 6.9)

**Tareekh:** 2026-12-08 &nbsp; **Branch:** `kashif-assignedmodules1` (`main` @ `fd99811` se)

**Development ke dauran kisi asal database par koi migration ya write nahi hui.** Saari database testing temporary PostgreSQL copy par hui.

## Khulasa

| Module | Haalat | Jo test se sabit hua | Jo sabit nahi hua |
|---|---|---|---|
| 6.4 Price forecasting | App mein juda | 14 aur 30 din par LSTM, last price se behtar | 7 din par pound MAE mein behtar nahi; VEXTRO ka taza price data nahi |
| 6.5 Review analytics | App mein juda; ensemble model serve hota hai | Test par macro-F1 0.741; purana English BERT 0.371 | Aspect accuracy (labels nahi); VEXTRO reviews par muqabla (18 test rows, sab positive) |
| 6.6 Personalization | App mein juda; behaviour se list badalti hai | Retail data par NDCG@10 0.115, popularity 0.057 | VEXTRO users par koi nateeja nahi (abhi history nahi) |
| 6.9 Inventory/demand | App mein juda | Forecast, last-week aur 28-day average se MAE, RMSE, WAPE mein behtar | Ramadan/Eid ka faida; asal SME sales par nateeja |

## 1. Module reports

Tafseel: [6.4](ml/price_forecasting/MODULE_6_4_COMPLETION.md) · [6.5](ml/sentiment/MODULE_6_5_COMPLETION.md) · [6.6](ml/personalization/MODULE_6_6_COMPLETION.md) · [6.9](ml/demand_forecasting/MODULE_6_9_COMPLETION.md)

### 6.4 AI Price Intelligence and Forecasting

**Masla:** ARIMA(0,1,0) sirf ek Tesco product par fit tha, is liye har forecast aakhri price dohrata tha.

**Ab:** VEXTRO ki price history se har variant ka forecast (7/14/30 din); last price, moving average, same day last week, drift, exponential smoothing, ARIMA, ek global LSTM aur ensemble ka rolling-origin muqabla; model tabhi "price wahi rahegi" ki jagah leta hai jab purani windows par error 5% se zyada kam ho aur 95% bootstrap samples mein bhi. Product page par forecast apne errors ke sath, aur offers ka score. Daily job (default band: `PRICE_FORECAST_SCHEDULER_ENABLED`).

**Test results** (UCI Online Retail II, GBP; relative MAE 1.0 se kam = last price se behtar):

| Horizon | Model | MAE | RMSE | WAPE % | Relative MAE |
|---|---|---:|---:|---:|---:|
| 7 din | Last price | 0.99 | 2.19 | 27.6 | 1.000 |
| | 7-day moving average | 1.08 | 1.80 | 30.0 | 1.053 |
| | ARIMA | 1.04 | 1.80 | 29.0 | 0.883 |
| | **LSTM (chuna)** | 1.00 | 1.91 | 27.9 | **0.770** |
| 14 din | Last price | 1.02 | 2.22 | 29.0 | 1.000 |
| | 7-day moving average | 1.04 | 1.78 | 29.4 | 0.891 |
| | ARIMA | 1.00 | 1.75 | 28.4 | 0.809 |
| | **LSTM (chuna)** | 0.94 | 1.90 | 26.8 | **0.655** |
| 30 din | Last price | 0.95 | 2.08 | 28.8 | 1.000 |
| | 7-day moving average | 0.91 | 1.69 | 27.6 | 0.974 |
| | ARIMA | 0.90 | 1.57 | 27.1 | 0.974 |
| | **LSTM (chuna)** | 0.82 | 1.70 | 24.7 | **0.746** |

LSTM har horizon par behtar **nahi** hai: 7 din par MAE mein last price ke barabar (1.00 vs 0.99), aur RMSE mein kisi bhi horizon par sab se acha nahi. 80% range asal mein 71-76% prices ko cover karti hai.

### 6.5 NLP Sentiment and Review Analytics

**Masla:** app mein sirf English BERT tha. Multilingual test par woh Roman Urdu ko aksar "positive" kehta tha ("Bilkul bekar mobile, paisay zaya ho gaye" bhi positive), aur aspect rules sirf English words jaante the.

**Ab:** XLM-RoBERTa + TF-IDF ensemble (English aur Roman Urdu); Roman Urdu aspect keywords; response mein model ka naam aur uske scores; XLM-R weights na hon to TF-IDF, aur PyTorch na ho to bhi API chalti hai. Model **validation** macro-F1 se chuna gaya; is evaluation mein test split ek hi dafa score hua; kisi comment ki copy do splits mein nahi.

**Test results** (5,683 reviews):

| Model | Accuracy | Macro precision | Macro recall | Macro-F1 | Roman Urdu F1 |
|---|---:|---:|---:|---:|---:|
| Hamesha "positive" (baseline) | 0.370 | 0.123 | 0.333 | 0.180 | 0.187 |
| English BERT (pehle) | 0.462 | 0.567 | 0.431 | 0.371 | 0.237 |
| XLM-R zero-shot | 0.581 | 0.581 | 0.565 | 0.556 | 0.551 |
| TF-IDF | 0.715 | 0.712 | 0.713 | 0.712 | 0.698 |
| XLM-R fine-tuned | 0.726 | 0.723 | 0.724 | 0.723 | 0.705 |
| **Ensemble (app mein)** | **0.743** | **0.741** | **0.742** | **0.741** | **0.729** |

Confusion matrix (ensemble; rows sach, columns prediction: negative, neutral, positive): `[1459, 325, 169]`, `[262, 1179, 189]`, `[268, 247, 1585]`.

- Ensemble, TF-IDF se 0.029 aur XLM-R se 0.017 behtar (95% bootstrap interval zero se upar).
- Taqreeban har chauthe review ka label ghalat ho sakta hai; neutral sab se mushkil (F1 0.70). Misal: "price ke hisaab se thk hai" ko negative kehta hai.
- VEXTRO ke apne 18 test reviews (sab positive) mein ensemble ne 13, TF-IDF ne 16 aur BERT ne 17 sahi padhe. Itne kam aur ek-tarfa data se muqabla nahi hota.
- CPU par 100 reviews wale product ka pehla view taqreeban 6 second (model load samet 15 second); phir cache se foran.

### 6.6 AI Personalization

**Masla:** user activity kahin store nahi hoti thi, aur ranker sirf star ratings leta tha jo VEXTRO consumer kabhi deta hi nahi. Sab ko ek jaisi list milti thi.

**Ab:** product views, comparisons, store clicks aur searches (`user_events` table); saved products aur price alerts bhi ranker tak pahunchte hain; content profile + item-item co-occurrence ka blend; naye products ke liye har 10 mein 1 jagah; page batata hai ke list personalised hai ya nahi aur kyun; user history mita sakta hai. Bina activity ke user ko list "personalised" nahi kehlati.

**Test window** (Online Retail II, 1,667 shoppers, 3,488 products; purchases ko actions mana gaya):

| Ranker | Precision@10 | Recall@10 | NDCG@10 |
|---|---:|---:|---:|
| Popularity | 0.0566 | 0.0174 | 0.0567 |
| Item-item only | 0.0880 | 0.0384 | 0.1019 |
| Content only | 0.0899 | 0.0415 | 0.1014 |
| **Blend (app mein)** | **0.0999** | **0.0459** | **0.1150** |

Blend ka farq popularity, item-item aur content teenon se bootstrap 95% interval mein zero se upar hai. Naye shopper ko popular products (NDCG@10 0.068); naye product ka recall@10 0.031 (reserved jagah ke baghair 0).

### 6.9 Smart Inventory and Demand Forecasting

**Masla:** poori history ka average hi forecast tha, aur safety stock daily sales ke standard deviation se.

**Ab:** har product ki apni daily sales se "combined" forecast (28-day average, weekday averages, exponential smoothing); har product par us ka MAE/RMSE/WAPE dono baselines ke sath; safety stock forecast ke 7-day errors se; data warnings (sales gap, purana data, kam history); reorder list mein days of cover forecast se.

**Test windows** (Online Retail II, 150 products, 14 din):

| Forecast | MAE | RMSE | Daily WAPE % | 14-din total WAPE % |
|---|---:|---:|---:|---:|
| **Combined (app mein)** | 9.79 | 46.58 | 110.8 | 65.6 |
| Same weekday last week | 10.98 | 57.09 | 124.1 | 76.1 |
| 28-day average | 10.11 | 47.10 | 114.3 | 69.2 |
| Purana tareeqa (all-history average) | 10.43 | 47.86 | 117.9 | 76.4 |

- Forecast **rough** hai: 14 din ka total bhi bikne wali units ka taqreeban do-tihai ghalat ho sakta hai (is data mein zyada tar din sale zero hoti hai).
- Har product ka alag method chunna, aur holiday calendar, dono se behtari **nahi** hui, is liye band hain. Calendar ne test par nateeja bohat kharab kiya (+45.7 WAPE points).
- **Stock simulation (95% service level):** naya rule taqreeban aadha stock rakhta hai. Barabar stock par zyada demand poori karta hai, lekin **same 95% setting par validation period mein stock-out wale din 1.3% se 3.0% hue** (test mein 3.0% se 3.6%). Kam stock-out chahiye to service level barhayen.

## 2. Changed files

Poori list `git status` se milti hai. Area ke hisab se:

**Backend (badli):** `api/routes/price_intelligence.py`, `api/routes/recommendations.py`, `core/config.py`, `core/scheduler.py`, `models/__init__.py`, `models/price_forecast.py`, `repositories/recommendation_repository.py`, `schemas/price_intelligence.py`, `services/{price_intelligence,recommendation,review_nlp,smart_inventory,sme_dashboard}_service.py`, `scripts/seed_model_test_data.py`

**Backend (nayi):** `models/user_event.py`, `schemas/user_events.py`, `services/{price_forecast_publisher,price_insights_service,user_event_service}.py`, `scripts/publish_price_forecasts.py`, 6 migrations (section 3), `tests/{test_price_forecast_publisher,test_recommendation_events,test_review_insights}.py`

**Frontend:** `components/{MarketplaceListingCard,OfferComparison,PriceForecastCard,ReviewInsightsCard,SMEInventoryAdvice}.jsx`, `pages/{Comparison,Privacy,ProductDetail,Products,Recommendations}Page.jsx`, `services/{catalog,recommendation}Service.js`; nayi `components/PriceValueCard.jsx`, `context/useActivityTracking.js`

**ML 6.4:** nayi `price_forecasting/{benchmark,engine,forecasters,lstm,metrics,series}.py`; badli `inference.py`, `README.md`, sample response

**ML 6.5:** nayi `sentiment/{classifier,evaluate_multilingual,evaluation_metrics,finetune_xlmr,language,multilingual_data,multilingual_tfidf,text_normalization,train_multilingual,xlmr}.py`, `roman_urdu_vocab.txt`; badli `aspects.py`, `models.py`, `service.py`, `summarize.py`

**ML 6.6:** nayi `personalization/{behaviour,evaluate_behaviour}.py`; badli `contracts.py`, `service.py`, `schema.py`, `inspect.py`, docs

**ML 6.9:** nayi `demand_forecasting/{engine,benchmark,events}.py`; badli `contracts.py`, `service.py`, sample response

**ML tests:** nayi `test_{behaviour_recommendations,demand_engine,price_engine,sentiment_models}.py`; badli `test_{module_integration,personalization_preparation,price_forecast_inference,recommendation_service,smart_inventory}.py`

**Docs aur config:** 4 module reports, `README.md`, `ml/INTEGRATION.md`, `.gitignore`, `.gitattributes`, `.dockerignore`, is report ki file. Artifacts `ml/artifacts/` mein (section 4).

**Sharing ke liye:** `ml/shared/device.py` (CPU/GPU), `ml/check_models.py`, `ml/sentiment/{evaluate_aspects,weights}.py`, `ml/tests/{test_demand_weather,test_sentiment_weights,test_model_sharing}.py`

**Dependency:** `backend/requirements.txt` mein `joblib==1.6.0` add kiya (naya TF-IDF model ise import karta hai). Kuch install ya upgrade nahi hua; yeh scikit-learn ke sath pehle se aata hai.

**Maujooda tests jo jaan boojh kar badle** (har jagah purana test purane behaviour ko sahi maanta tha):

| Test file | Pehle | Ab |
|---|---|---|
| `ml/tests/test_price_forecast_inference.py` | Girti hui price par bhi forecast aakhri price | Forecast girta rehta hai; errors usi history ki test windows se |
| `ml/tests/test_recommendation_service.py` | Rating ke baghair view ko interest na maano | View interest hai (rating nahi); query `user_events`, watchlist aur alerts parhti hai |
| `ml/tests/test_module_integration.py` | `price-arima-v1`, `demand-sarima-v1` | `price-engine-v2`, `demand-engine-v2`; kabhi na badli price par confidence label `low` |
| `ml/tests/test_smart_inventory.py` | Purane demand model ka jawab | Naye demand engine ka jawab |
| `ml/tests/test_personalization_preparation.py` | "Koi event table nahi" | `user_events` table maujood hai |

Maujooda backend test files mein koi tabdeeli nahi hui.

## 3. Database migrations

| Revision | Kya karta hai |
|---|---|
| `d4e8c91f2a73`, `e7a2b35c9f81`, `f8b5d241ab6c` | Member 3 ke pehle wale review sentiment, recommendation aur demand forecast tables (asal DB mein pehle se hain) |
| `d9b2e6f4a1c7` | Member 3 aur `main` ki migration history ko jorta hai |
| `a1f4c8e2b7d3` | `price_forecasts` mein `wape`, `relative_mae`, `evaluation` columns (nullable) |
| `b7e3d9a4c1f2` | Nayi `user_events` table (head) |

Chalayi gayi sirf temporary copies par. Asal DB ki restored copy par upgrade aur downgrade dono chale aur koi row nahi miti. Apne database par upgrade backup ke baad chalayen (section 11).

## 4. Trained models aur artifacts

| Module | Model | Jagah (`ml/artifacts/`) | Git mein jayega? |
|---|---|---|---|
| 6.4 | Global price LSTM | `price_forecasting/lstm/model.pt` (48 KB); results `price_forecasting/benchmark_online_retail_ii.json` | Haan |
| 6.5 | Multilingual TF-IDF | `sentiment_multilingual/tfidf/model.joblib` (5.5 MB) | Haan |
| 6.5 | Fine-tuned XLM-RoBERTa | `sentiment_multilingual/xlmr/` (1.1 GB) | Haan, Git LFS |
| 6.5 | English BERT (pehle se) | `sentiment_bert/fine_tuned/` (418 MB) | Haan, `ml/github_parts/` ke tukron mein |
| 6.6 | Koi trained weights nahi: ranker events se request par chalta hai | `personalization/behaviour_config.json`, `behaviour_evaluation.json` | Haan |
| 6.9 | Koi trained model nahi: har request par forecast | `demand_forecasting/engine_policy.json`, `engine_benchmark.json` | Haan |

Training: LSTM 57,416 training windows, 14 epochs (best 6). XLM-RoBERTa fine-tune: 26,495 reviews, 2 epochs, CPU par 2 ghante 6 minute (validation macro-F1 0.705 phir 0.724). TF-IDF: validation macro-F1 0.721. Ensemble mein XLM-R ka hissa 0.40 (validation par chuna, 0.753).

## 5. Datasets

| Dataset | Kis ke liye | Size |
|---|---|---|
| UCI Online Retail II (UK retailer, 2009-2011) | 6.4, 6.6, 6.9 | 1,067,371 invoice lines. 6.4: 100 products x 365 din; 6.6: test 1,667 shoppers, 3,488 products; 6.9: 150 products |
| UCI Roman Urdu Data Set (id 458), human labels | 6.5 | 19,408 reviews |
| UCI RUSAD (id 854, CC BY 4.0), human labels | 6.5 | 10,856 (positive/negative) |
| Amazon Reviews 2023 (McAuley Lab), star-rating labels | 6.5 | 7,486 English |
| VEXTRO stored reviews, star-rating labels | 6.5 | 119 (sab positive). Kul 37,869: train 26,495, validation 5,691, test 5,683 |
| VEXTRO ka apna data | Sirf app testing | Price history 25 Sep 2026 par ruk jati hai; 240 stored reviews; user activity history nahi; demo sales seeded |

Yeh datasets repository mein nahi hain.

## 6-7. Metrics aur baseline comparisons

Section 1 ki tables mein, aur har module report mein poori tables, intervals aur validation numbers ke sath.

## 8. Tests

| Suite | Pass | Fail | Skip | Pehle (badlav ke baghair `main`) |
|---|---:|---:|---:|---|
| Backend (pytest) | 912 | 1 | 0 | 899 pass, yahi 1 fail |
| ML (pytest) | 245 | 0 | 2 | 186 pass |
| Scraper | nahi chali | | | 511 pass |
| Frontend | production build pass | | | unit tests nahi (vitest installed nahi) |

- **1 fail:** `tests/test_admin_users.py::test_admin_can_search_and_filter_users`. `main` par bhi fail hota hai; admin module in 4 modules mein nahi, aur is se juri koi file nahi badli. Chaaron modules ka koi test fail nahi.
- **2 skip:** purane demand tests ko Kaggle ki `Amazon.csv` chahiye jo is machine par nahi.
- **Scraper:** koi scraper file nahi badli aur Scrapy ab installed nahi, is liye dobara nahi chali.
- Sab database tests temporary PostgreSQL (port 5433) par chale. Python 3.11 use hua (limitation 7).

## 9. Frontend/backend integration

| Feature | API | UI | Kaise check hua |
|---|---|---|---|
| Price forecast, offer score | `GET /api/v1/products/{id}/forecast`, `/price-insights` | `PriceForecastCard`, `PriceValueCard` | Tests; browser (seeded DB) |
| Review insights | `GET /api/v1/products/{id}/review-insights`, `POST /api/v1/internal/ml/review-insights/infer` | `ReviewInsightsCard` | Tests; asal stored reviews par API (restored DB copy); browser: Reviews tab par percentages, aspects, summary aur ensemble ka naam |
| Recommendations | `GET /api/v1/recommendations`, `POST`/`DELETE /recommendations/events` | `RecommendationsPage`, `PrivacyPage`, activity tracking | Tests; browser: views/search ke baad list badli, history clear hui |
| Inventory advice | `GET /api/v1/sme/organizations/{id}/products/{id}/inventory-advice` | `SMEInventoryAdvice` | Tests; browser (method, errors, order quantity dikhe) |
| SME demand forecast, reorder | `GET .../demand-forecast`, `.../reorder-recommendations` | SME dashboard pages | Tests; browser |
| Daily price forecast job | APScheduler (03:00, default band) | - | Test: enable karne par job register hoti hai |

## 10. Baqi limitations aur wajah

1. **Real price forecasts nahi:** VEXTRO price capture 25 Sep 2026 par ruki hai (publisher: 0 published, 212 skipped). Scraper ko kam az kam 28 din dobara chalana hoga.
2. **6.6 ka VEXTRO par nateeja nahi:** user activity history maujood nahi thi.
3. **Ramadan/Eid:** Pakistani sales history nahi, is liye napa nahi ja sakta. **Mausam** UK data par test hua aur forecast kharab kiya (14-day WAPE: validation +3.7, test +2.4 points), is liye band hai; Pakistani saamaan par nateeja alag ho sakta hai.
4. **Demographic cold start mumkin nahi:** VEXTRO demographic data store nahi karta.
5. **XLM-R ke liye `git lfs pull` chahiye** (taqreeban 1.1 GB download); us ke baghair app TF-IDF model chalati hai. **GPU path kisi asal GPU par nahi chala.** Aspect accuracy napne ke liye `python -m sentiment.evaluate_aspects sample` se sheet banayen, 200 reviews label karein, phir `... score` chalayen.
6. **Review summary ka DistilBART model download nahi hua** (taqreeban 1.2 GB, aap ki ijazat chahiye): summary reviews ke chune hue jumlon se banti hai.
7. **Python 3.12 par test nahi hua:** `backend/requirements.txt` ke numpy/pandas/scipy pins ke bajaye Python 3.11 environment use hua.
8. **Frontend unit tests nahi chale:** vitest installed nahi. Production build pass; ESLint mere badle hue files par pass (poore project par `vite.config.js` ka 1 purana error `main` se hai, jo maine nahi chheda).
9. **Test data poori tarah untouched nahi:** 6.4 mein selection rule sakht kiya gaya, 6.6 mein search ranges barhayi gayin, aur 6.9 mein do policy options test results dekhne ke baad add hue. 6.5 ka split Member 3 ke pehle wale local experiments jaisa hi hai (same sources aur seed), is liye zyada tar test reviews wahan pehle score ho chuke the. Har choice phir bhi validation par hui.
10. **`alembic check` drift (pehle se):** `demand_forecasts`, `review_sentiments`, `recommendations`, `product_similarities` tables ke ORM models nahi hain.
11. **6.5 accuracy aur speed:** macro-F1 0.74; mixed review ko ek hi overall label; Urdu script ka evaluation nahi (sirf 4 rows). Ensemble ke liye 1.1 GB model memory mein rehta hai aur CPU par bare products ka pehla view slow hai (`xlmr` folder hata dein to TF-IDF chalta hai: bohat tez, macro-F1 0.71).

## 11. App chalane ka tareeqa

Poori instructions [README.md](README.md) mein hain, jin mein "Trained models" section bhi hai (Git LFS, CPU/GPU).

Maujooda database par naye migrations se pehle backup lein, phir `backend` folder se:

```powershell
alembic upgrade head
```

Price forecasts publish karne ke liye (pehle `--dry-run` se dekh lein):

```powershell
python scripts/publish_price_forecasts.py --dry-run
```
