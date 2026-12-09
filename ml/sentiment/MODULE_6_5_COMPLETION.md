# Module 6.5: NLP Sentiment and Review Analytics

Completion report, 8 December 2026. Model numbers come from `python -m sentiment.evaluate_multilingual` (saved in `ml/artifacts/sentiment_multilingual/evaluation.json`). Application behaviour was checked with tests and real API calls on this branch.

## The problem

The application served one English BERT model, trained on English Amazon cell-phone reviews with star-rating labels. On its own English test set (12,164 reviews) it scored accuracy 0.906 and macro-F1 0.768. Pakistani reviews mix English and Roman Urdu, and on the multilingual test set below the same model scores macro-F1 0.371 (Roman Urdu 0.237): it calls most Roman Urdu text positive, including "Bilkul bekar mobile, paisay zaya ho gaye" and "acha nahi hai". The aspect rules only knew English words.

## What changed

- **Served model** (`classifier.py`). The app loads the first model in `selection.json` whose files are present: the XLM-RoBERTa + TF-IDF ensemble, then XLM-RoBERTa, TF-IDF, English BERT. The API response names the model, its validation and test macro-F1, and what was skipped. Changed artifact files are reloaded without a restart.
- **Without the large weights.** The XLM-RoBERTa weights are 1.1 GB and are stored with Git LFS. A clone that has not run `git lfs pull` serves the TF-IDF model (5.5 MB) and says so. The API also runs on a machine without PyTorch.
- **Roman Urdu aspects** (`aspects.py`). Quality, shipping and durability are found in Roman Urdu, common misspellings included, and clauses are split at "lekin", "magar" and similar words.
- **Summary** (`summarize.py`, `models.py`). Sentences copied from reviews without a full stop are kept apart. Roman Urdu is never sent to the English summarizer. DistilBART is used only if it is already installed (a page view never starts a download).
- **Caching.** Results are cached per product. Without the summarizer the cache lasts 15 minutes.
- **UI.** The product page's Reviews tab shows the overall label, percentages, the three aspects with a quote, the summary and the name of the model.

## Data

| Source | Labels | Rows |
|---|---|---:|
| UCI Roman Urdu Data Set (id 458) | human, 3 classes | 19,408 |
| UCI RUSAD (id 854, CC BY 4.0) | human, positive/negative | 10,856 |
| Amazon Reviews 2023 (McAuley Lab), English | star ratings (weak) | 7,486 |
| VEXTRO stored reviews (seed reviews excluded) | star ratings (weak), all positive | 119 |
| **Total** | | **37,869** |

Languages: Roman Urdu 24,687, English 8,891, mixed 4,257, Urdu script 4, unknown 30 (a word-list rule, `language.py`).

Each source is split 70/15/15 (stratified, seed 42): **train 26,495, validation 5,691, test 5,683**. Copies are removed across sources. 45 training rows that matched a held-out comment after spelling normalisation, 28 repeated training rows, 10 test rows that matched a validation comment and 4 repeated held-out rows were removed. A test checks that no normalised comment appears in two splits. The split uses the same sources and seed as Member 3's earlier local experiments, so most test reviews had already been scored there; every choice in this version (features, epoch, ensemble weight, served model) was made on validation.

## Models

- **TF-IDF:** character 2-5 grams and word 1-2 grams with logistic regression (balanced classes, C=1.0). Chosen on validation from four feature sets (validation macro-F1 0.711 to 0.721; Roman Urdu spelling normalisation did not help and is not used).
- **XLM-RoBERTa:** `cardiffnlp/twitter-xlm-roberta-base-sentiment` fine-tuned for 2 epochs on the CPU (2 h 6 min): batch 24, learning rate 2e-5, max length 96 (160 at inference), embeddings and 4 layers frozen. Validation macro-F1 0.705 after epoch 1, 0.724 after epoch 2.
- **XLM-RoBERTa zero-shot:** the same base model without fine-tuning, for comparison only.
- **Ensemble:** XLM-R share 0.40, TF-IDF 0.60, the best of 21 weights on validation.

The served model is the one with the highest **validation** macro-F1 (ties go to the cheaper model). The test split was scored once.

## Test results (5,683 reviews)

| Model | Validation macro-F1 | Accuracy | Macro precision | Macro recall | Macro-F1 (95% interval) | ms per review, CPU |
|---|---:|---:|---:|---:|---|---:|
| Always "positive" | 0.180 | 0.370 | 0.123 | 0.333 | 0.180 (0.175-0.184) | - |
| English BERT (before) | 0.368 | 0.462 | 0.567 | 0.431 | 0.371 (0.358-0.384) | 52 |
| XLM-R zero-shot | 0.569 | 0.581 | 0.581 | 0.565 | 0.556 (0.542-0.569) | - |
| TF-IDF | 0.721 | 0.715 | 0.712 | 0.713 | 0.712 (0.701-0.725) | 0.23 |
| XLM-R fine-tuned | 0.724 | 0.726 | 0.723 | 0.724 | 0.723 (0.711-0.735) | 62 |
| **Ensemble (served)** | **0.753** | **0.743** | **0.741** | **0.742** | **0.741 (0.730-0.752)** | 63 |

The ensemble beats XLM-R by 0.017 (95% interval 0.009 to 0.025), TF-IDF by 0.029 (0.019 to 0.037), zero-shot by 0.185 and English BERT by 0.370.

Ensemble per class and confusion matrix (rows true, columns predicted):

| True \ Predicted | Negative | Neutral | Positive | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Negative | 1,459 | 325 | 169 | 0.734 | 0.747 | 0.740 |
| Neutral | 262 | 1,179 | 189 | 0.673 | 0.723 | 0.697 |
| Positive | 268 | 247 | 1,585 | 0.816 | 0.755 | 0.784 |

English BERT predicts positive for 1,457 of the 1,953 negative reviews.

### By language (macro-F1)

| Language | Reviews | English BERT | TF-IDF | XLM-R | Ensemble |
|---|---:|---:|---:|---:|---:|
| Roman Urdu | 3,698 | 0.237 | 0.698 | 0.705 | **0.729** |
| English | 1,321 | 0.608 | 0.744 | 0.766 | **0.771** |
| Mixed | 660 | 0.406 | 0.712 | 0.735 | **0.738** |

### By source (macro-F1)

| Source | Reviews | English BERT | TF-IDF | XLM-R | Ensemble |
|---|---:|---:|---:|---:|---:|
| UCI Roman Urdu (3 classes) | 2,912 | 0.207 | 0.650 | 0.644 | 0.673 |
| RUSAD (positive/negative) | 1,630 | 0.412 | 0.810 | 0.826 | 0.841 |
| Amazon English (stars) | 1,123 | 0.721 | 0.755 | 0.778 | 0.780 |
| VEXTRO (stars, all positive), reviews read as positive | 18 | 17 | 16 | 13 | 13 |

On the 1,468 test reviews with a negation word the ensemble scores macro-F1 0.701 (TF-IDF 0.660, English BERT 0.441). Thirteen held-out rows were also in the English BERT training data, which can only favour that model.

**VEXTRO's own reviews are too few to rank models:** 18 test rows, all with positive stars, so "always positive" would get all 18. The ensemble's five misses are mixed reviews (good product, late delivery), two-word reviews ("Original fone") and one Roman Urdu sentence of satisfaction read as negative.

## Aspect sentiment

The served model classifies the clauses that mention each aspect. There is no aspect-labelled data, so **no aspect accuracy is claimed** yet. To measure it, label the 200 reviews in `ml/datasets/aspect_labels/aspect_labels.csv` (not in git; `python -m sentiment.evaluate_aspects sample` creates it) and run `python -m sentiment.evaluate_aspects score` from `ml/`. The sheet holds no model output, so the labels are not led by it. A quarter of the reviews have no aspect keyword, to catch missed mentions.

## Real API checks

`GET /api/v1/products/{id}/review-insights` on a restored copy of the project database (240 real stored reviews):

| Product | Reviews | Positive / neutral / negative | First call | Repeat call |
|---|---:|---|---:|---:|
| 1 | 15 | 6 / 5 / 4 | 10.8 s (loads the model) | 0.01 s |
| 33 | 7 | 7 / 0 / 0 | 0.35 s | 0.02 s |
| 34 | 7 | 6 / 1 / 0 | 0.74 s | 0.03 s |
| 32 | 6 | 6 / 0 / 0 | 0.51 s | 0.01 s |

On the seeded demo database a product with 100 reviews took 5.9 s on first view (15 s including the model load) and 0.02 s from the cache.

Single sentences (illustrations, not a metric):

| Review | English BERT | TF-IDF | Ensemble (served) |
|---|---|---|---|
| delivery bohat late thi | positive | positive | negative |
| Bohat acha phone hai, camera zabardast hai | positive | positive | positive |
| Bilkul bekar mobile, paisay zaya ho gaye | positive | negative | negative |
| acha nahi hai | positive | positive | negative |
| battery theek hai lekin charging slow hai | neutral | negative | negative |
| price ke hisaab se thk hai (fine for the price) | positive | neutral | negative (wrong) |
| The screen is great but the battery died in a week. | neutral | neutral | neutral |
| Parcel received. Will update after use. | positive | neutral | neutral |

For the seventh review the aspects come out as quality positive ("The screen is great") and durability neutral ("the battery died in a week."); the durability label is wrong.

In the browser, the Reviews tab showed the percentages, aspects, summary and "Sentiment model: XLM-RoBERTa and TF-IDF ensemble (multilingual BERT)", and every API request returned 200.

`POST /api/v1/internal/ml/review-insights/infer` takes a positive `product_id` and review texts with `X-Ingestion-Key`. An empty list, a review over 10,000 characters or more than 1,000 reviews returns 422.

## Moving the large model

The XLM-RoBERTa weights come with `git lfs pull`. To copy them without GitHub, `python -m sentiment.weights pack <zip>` packages the files and records their SHA-256 in `ml/artifacts/sentiment_multilingual/xlmr_manifest.json`, and `python -m sentiment.weights install <zip>` installs them only if every file matches.

Before sharing, a phone number that had reached the TF-IDF vocabulary from review text was renamed to a placeholder. No validation or test label changed. `TfidfSentiment.save` now does this for every new model.

The device is chosen automatically (NVIDIA GPU if usable, else CPU; `VEXTRO_DEVICE` overrides). The GPU path has not been run on a real GPU.

## Limitations

- About one review in four gets the wrong label. Neutral is the hardest class, and a mixed review gets only one overall label.
- Urdu script is not evaluated (4 rows).
- Amazon and VEXTRO labels are star ratings, not human sentiment labels.
- XLM-R was still improving after the second epoch; longer training or a GPU may help.
- The ensemble keeps a 1.1 GB model in memory and is slow on a CPU for products with many reviews. Without the `xlmr` folder the app serves TF-IDF: 0.23 ms per review at macro-F1 0.712.
- DistilBART (about 1.2 GB) is not installed on this machine, so summaries quote the reviews. To install it, run `python -c "from sentiment.summarize import load_summarizer; load_summarizer()"` from `ml/`. The summarizer's earlier ROUGE measurements are in `ml/artifacts/sentiment_summary/` and were not re-run.

## Reproduce

Put the datasets under one folder (`roman_urdu_458/`, `rusad_854/`, `amazon_2023/`, `vextro_reviews/`), set `VEXTRO_ML_DATA` to it, and from `ml/`:

```
python -m sentiment.train_multilingual
python -m sentiment.finetune_xlmr
python -m sentiment.evaluate_multilingual
```

The datasets are not in the repository.
