# Module 6.5 completion report

Module 6.5 is one inference service. It uses the prepared review cleaner,
the fine-tuned sentiment checkpoint, the aspect clause rules, and the
TextRank plus DistilBART summaries. No model was retrained for this step,
and no database table was added.

## Service

`POST /api/v1/internal/ml/review-insights/infer` takes a positive integer
`product_id` and the review texts. It requires `X-Ingestion-Key`, the same
header as price-forecast inference. The id is not looked up in the product
database. An empty collection, a non-positive id, a review over 10,000
characters, and a batch over 1,000 reviews return a 422 error.

Predictions are batched 16 at a time. The sentiment model reads the first
128 tokens. The summarizer reads at most 512 tokens of the evidence packet.
On this run both models used the RTX 3050: the sentiment checkpoint has
109,484,547 parameters and DistilBART has 305,510,400 parameters.

`overall_sentiment` is the majority predicted label. Percentages are the
largest-remainder integers of those counts and sum to 100. A count tie is
`mixed`. Aspect labels are the same rule applied to the clauses that mention
the aspect. Absent aspects are `not_mentioned`.

## Sample measured on the saved models

The request is three reviews and `product_id` 101. That id is only the
caller id.

Counts were 1 positive and 2 negative, so the percentages are 33, 67, and 0.
Overall sentiment is negative.

| Aspect | Label | Votes |
|---|---|---|
| Quality | mixed | 1 positive, 1 neutral |
| Shipping | mixed | 1 positive, 1 negative, 1 neutral |
| Durability | negative | 1 negative, confidence 0.9897 |

The positive quality clause is "The phone looks amazing and has a beautiful display". "The screen is sharp" was predicted neutral. "the delivery was late" was predicted neutral, "delivery was fast." positive, and "The package arrived late." negative. Durability evidence is "the battery stopped working after two months."

The extractive summary keeps the late delivery. The abstractive summary is:

"The phone looks amazing and has a beautiful display, but the battery stopped working after two months ."

It does not repeat the late-delivery sentence. The space before the final period is the generator's spacing.

## Sentiment evaluation

These figures are the saved test of the fine-tuned checkpoint against the
rating-derived labels. The test split has 12,164 reviews. It was not used to
choose the checkpoint. The labels are star ratings, not a separate human
sentiment annotation.

| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| Negative | 0.8664652567975831 | 0.9183477425552353 | 0.8916524172236904 | 3123 |
| Neutral | 0.46117084826762245 | 0.44727694090382386 | 0.4541176470588235 | 863 |
| Positive | 0.9681925907446676 | 0.9491318170701883 | 0.9585674590923124 | 8178 |
| Macro | 0.7652762319366243 | 0.7715855001764158 | 0.7681125077916088 | 12164 |

Accuracy is 0.9056231502795133. Loss is 0.7323667770754926.

Confusion matrix, rows true negative, neutral, positive, and columns the same order:

|  | Predicted negative | Predicted neutral | Predicted positive |
|---|---:|---:|---:|
| Negative | 2868 | 189 | 66 |
| Neutral | 288 | 386 | 189 |
| Positive | 154 | 262 | 7762 |

The majority baseline, which always predicts positive, has accuracy
0.6723117395593555 and macro F1 0.2680169108248943. The pretrained encoder
with the untrained classification head, scored before any optimizer step,
has accuracy 0.0864847089773101 and macro F1 0.08406621180790314.

## Aspect evaluation

Supervised aspect accuracy is null. The prepared file has no quality,
shipping, or durability labels, so a classification report for aspects
would not be a measured result.

## Summarization evaluation

There is no human reference summary. ROUGE below is unstemmed overlap on
the four evaluated products. It is not accuracy against a gold summary.

| Comparison | ROUGE-1 F1 | ROUGE-2 F1 | ROUGE-L F1 |
|---|---:|---:|---:|
| Abstractive against extractive sentences | 0.355812 | 0.270026 | 0.335193 |
| Abstractive against the evidence packet | 0.495416 | 0.479964 | 0.483855 |

ROUGE-1 precision against the evidence packet averages 1.0. A human reading
of those four products found that matching words can still join two reviews
into one unsupported sentence. That note is in
`ml/artifacts/sentiment_summary/human_review.json`.

## Tests

`python -m pytest tests` from `ml` passed 63 tests. Eight of them cover the
integrated service: percentage totals, majority and tie labels, missing
aspects, HTML preprocessing, empty and invalid requests, the saved
evaluation files, and the response schema. They do not reload the
checkpoints. The full FastAPI client was not run here because that suite
uses the Postgres test database.
