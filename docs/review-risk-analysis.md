# Explainable suspicious-review analysis (`review-risk-v3`)

`review-risk-v2` kept every v1 rule below and added three signals: the trained text classifier (`ml/trust_verification`, model card in its README), a same-day review burst, and reviewer activity across listings of one store.

`review-risk-v3` (6 Dec 2026) keeps every v2 rule and handles text that is not a review of the product at all. On PriceOye, people use the review box for questions, sale or exchange ads with a phone number, and support requests; a Friends Home review widget stored two "reviews" that only repeat the product name. v3 adds an **advertisement** signal (+40) for a Pakistani mobile number, or a sale/exchange offer with another contact detail, and records **not a review** (no weight) for a question on its own or text that only repeats the listing title. The text model is not applied to not-a-review texts, because its training data holds no such texts. On the 4,237 stored reviews on 6 Dec 2026, v3 found 17 advertisements, 35 question-only texts and 6 product-name-only texts; levels went from 4,224 low / 13 medium / 0 high (v2) to 4,207 / 29 / 1 (v3). All 17 level changes are advertisements; the one high is an exchange ad that the text model also flagged (two signals). Skipping the text model for not-a-review rows changed no score: 37 of the 41 are shorter than the model's 13-word minimum, and the other 4 scored below its threshold. v1 and v2 results stay stored next to v3 results; `backend/scripts/reanalyze_reviews.py` scores all stored reviews with the current version and recalculates seller trust.

This module evaluates *suspicious characteristics*, not proven fraud. It uses persisted `raw_reviews` only. The source text remains unchanged; text comparison uses Unicode NFKC, case-folding, and collapsed whitespace. Near similarity additionally removes punctuation and uses Dice similarity over unique character trigrams. Texts shorter than 20 comparable characters or four words are excluded from duplicate similarity to avoid elevating generic praise such as “Good”. Strong near similarity starts at 0.85; moderate similarity starts at 0.75. Exact normalized-text matches take precedence so duplicate weights do not stack.

## Capability matrix

| Signal | Status | Evidence/guard |
| --- | --- | --- |
| Exact text duplicate, near duplicate | Implemented | Listing-local persisted text and similarity counts |
| Review length and very short extreme rating | Implemented | Character/word counts; short rating is only +3 |
| Rating/text disagreement | Conditionally implemented | English-only limited lexicon, two unnegated polarity words; no claim of general sentiment accuracy |
| Excess capitalization, punctuation, repeated words | Conditionally implemented | Text-present weak signal; ordinary punctuation alone does not score |
| Verified purchase | Conditionally implemented | `true` reduces risk; `false` and `null` add no risk |
| Reviewer repetition / repeated wording | Conditionally implemented | Same non-null marketplace reviewer ID and strong wording similarity on the same listing; display names never assert identity |
| Temporal burst / review timing | Conditionally implemented | v1: at least three strongly similar reviews within 24 hours. v2: five or more reviews on one listing on the same day, whatever the wording (weak, +10). Stores publish review dates without times, so a day is the smallest window the evidence supports |
| Generated or templated wording (v2) | Implemented | Trained TF-IDF + logistic regression model; only reviews with at least the model's `min_words` (13) are scored |
| Reviewer activity across listings (v2) | Conditionally implemented | Same marketplace reviewer ID on three or more listings of one store on the same day; only Daraz publishes reviewer IDs |
| Advertisement / contact details (v3) | Implemented | Pakistani mobile number (03xx…, +92 3xx…, any separators) in a text of at most 60 words, or beside a sale/exchange phrase in a longer one; or a sale/exchange phrase together with a WhatsApp, e-mail or "contact me" detail. A long complaint quoting a complaint or helpline number is a review and does not count. "PTA approved", "10/10", prices, specifications and IMEI numbers alone do not count |
| Not a review: question or product name only (v3) | Implemented, no weight | Question: at most 30 words, ends with "?", and every sentence is a question, so a review that gives an opinion and then asks something is not counted. Product name only: text equal to the listing title after normalisation, or at least 90% similar to it. Recorded in `signals.not_a_review`; the text model is skipped for these rows |
| Rating distribution and listing concentration | Conditionally implemented | Factual 1–5 counts; +3 only for >=10 reviews, >=90% one extreme rating, and wording similarity |
| Repeated identical rating patterns, overall text diversity, helpful counts, seller review concentration | Conditionally available but not scored | Raw ratings/text/helpful counts/optional seller IDs exist, but these are not defensible standalone authenticity signals in v1 |
| Reviewer history across platforms, verified reviewer identity | Not available | Current data cannot support these signals |

## Scoring

Weights and thresholds are centralized in `review_risk_engine.py`. The score is the sum of activated weights, clamped to 0–100. Exact and near duplicate tiers are mutually exclusive. Scores 0–29 are **low**, 30–59 **medium**, 60–100 **high**.

| Signal | Weight / activation |
| --- | --- |
| Exact normalized text duplicate | +40, comparable text and >=1 other distinct review |
| Strong near duplicate | +25, max trigram Dice >=0.85 and not exact |
| Moderate similarity | +12, max similarity >=0.75 and <0.85 |
| Rating/text conflict | +15, rating <=2 with >=2 positive words or >=4 with >=2 negative words, no opposing words; local two-word negation guard |
| Similar review burst | +15, >=2 strongly similar peers timestamped within 24h of review |
| Reviewer repeated wording | +10, same non-null marketplace reviewer ID and strong similarity |
| Short extreme rating | +3, 1–2 words with rating 1 or 5 |
| Excessive formatting | +4, repeated word triple or combined >=80% uppercase and >=4 repeated `!`/`?` with >=12 letters |
| Extreme rating context | +3, >=10 listing reviews, >=90% 1-star or 5-star and at least moderate text similarity |
| Verified purchase | −10, only when marketplace evidence is explicitly `true` |
| Text model, strong (v2) | +35, model probability >=0.90 |
| Text model, flagged (v2) | +20, probability at or above the model's validation threshold (0.41) and below 0.90 |
| Same-day review burst (v2) | +10, >=5 reviews on the listing with the same review date |
| Reviewer same-day activity (v2) | +10, same reviewer ID on >=3 listings of one store on the same date |
| Advertisement (v3) | +40, phone number or sale offer with contact detail; also counted in `text_anomaly_score` |
| Not a review (v3) | 0, question only or product name only; the text-model weight is not applied |

No single signal reaches **high** (60) on its own; the strongest single signals, an exact duplicate or an advertisement, give 40.

`signals.applied_weights` records each activated component; reasons are human-readable and avoid fraud certainty. `duplicate_similarity_score` records factual maximum similarity as 0–100, while text/rating/temporal/reviewer anomaly fields record component-weight contributions for later academic analysis.

## Integration and API

Secure batch ingestion analyzes all reviews on the affected listing **only when new reviews were inserted**, within the same transaction. An unexpected analysis failure rolls back the batch, following existing operational error handling; a high-suspicion result is normal data, not a scrape error. Existing reviews can be reanalyzed via authenticated `POST /api/v1/products/{product_id}/review-analysis/run?listing_id=...`. This upserts on `(raw_review_id, analysis_version)` rather than creating duplicates. The authenticated `GET /api/v1/products/{product_id}/review-analysis` accepts optional `listing_id`, `platform_code` (one store's reviews), `page`, and `page_size` and returns total/analyzed counts, low/medium/high counts, high percentage, average score, exact/near counts, and paged review evidence. `GET /api/v1/products/{product_id}/reviews/{review_id}/analysis` reads one persisted result. Listing and review scoping are checked against the requested canonical product.

## Evaluation and limits

`backend/tests/fixtures/review_risk_scenarios.json` contains artificial, sanitized **scenario** data—not fraud ground truth or production data. Tests measure expected rule behavior and false-positive guards. The rules themselves have no accuracy figure. The text model has measured accuracy on held-out data and a local check on partly human-checked labels (most labels are still Claude drafts); both are in `ml/trust_verification/README.md`. The English polarity lexicon misses other languages, sarcasm, and nuanced negation. Display names are not trusted as identities. Optional timestamps/reviewer IDs/verified status may be absent. PriceOye review text is collected; Daraz review text mostly is not, because its review endpoint is disallowed by robots.txt. Ordinary similar or enthusiastic reviews can be legitimate, so even high suspicion must be reviewed as evidence rather than a verdict. The synchronous all-listing pairwise comparison is suitable for the current FYP scale but is O(n²) and should be capacity-tested before large-volume production ingestion. Future rule changes require a new `analysis_version` and reanalysis rather than silently changing the meaning of persisted scores (v1 to v2 and v2 to v3 followed this rule).
