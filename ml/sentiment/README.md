# Review NLP inference

This is the module 6.5 inference service. It preprocesses the reviews in a
request, predicts overall sentiment, predicts quality, shipping, and
durability, and builds an extractive summary and an abstractive summary.
Training is unchanged: the sentiment checkpoint is the fine-tuned
`bert-base-uncased` model, and the summarizer is pretrained DistilBART.

The Amazon cell-phone reviews are the method proof. They are not Daraz or
PriceOye reviews, and a caller-supplied `product_id` is not an Amazon ASIN.

## Endpoint

Review ingestion and review-risk scoring already exist. This route does not
replace them and does not read or write the database.

`POST /api/v1/internal/ml/review-insights/infer`

Header: `X-Ingestion-Key: <configured ingestion key>`

`product_id` must be a positive integer. It is copied from the request. A
missing or non-positive id is rejected. The route does not check whether
that id exists in the product tables.

A request needs 1 to 1000 reviews. Each review can be at most 10,000
characters. An empty list, a blank review, and a review that is empty after
preprocessing are rejected with a 422 response.

## Response

`overall_sentiment` is the prediction with the largest count. The percentages
are those counts converted to integers that sum to 100. A count tie is
`mixed`.

`aspects` uses the same fine-tuned classifier on the clauses that mention
each aspect. An aspect with no mention is `not_mentioned`. A tie across the
mentioning reviews is `mixed`.

`summary` is the abstractive summary when DistilBART returns text, and the
extractive summary otherwise. `extractive_summary` is always the copied
sentences.

The sample request and the measured response are:

- `samples/review_nlp_request.json`
- `samples/review_nlp_response.json`

## Saved evaluation

Sentiment test metrics, including the confusion matrix, are in
`ml/artifacts/sentiment_bert/results.json`. Summary ROUGE is in
`ml/artifacts/sentiment_summary/evaluation.json`. There is no aspect
accuracy because the reviews have no aspect labels.

## Tests

From `ml`:

```text
python -m pytest tests/test_review_nlp_service.py
```

Those tests inject a classifier. They do not load the neural checkpoints.
