# Review Data Foundation

This module stores normalized marketplace review evidence for later analysis.
It does not calculate sentiment, suspicious-review probability, authenticity,
or seller trust.

## Source capability

| Field | Daraz | PriceOye |
|---|---|---|
| Review text | Available (`reviewContent` of Daraz's review service, read through the proxy pool since 10 Dec 2026; the form labels "Content:/Subcategory:/Depth:" are removed) | Available per visible review record; a missing value is accepted as a rating-only review |
| Rating | Available, 1–5 | Available as 1–5 rendered stars |
| External review ID | Available (`reviewRateId`) | Unavailable in the rendered review record |
| Reviewer display name | Available, masked by Daraz (`M***i`) | Available |
| Reviewer identifier | Available (`buyerId`) | Unavailable |
| Review date | Available at day precision (`boughtDate`) | Available at day precision |
| Helpful votes | Available (`upVotes`) | Unavailable |
| Verified purchase | Available (`isPurchased`) | Available |
| Seller information | Not present in the current category-list collector | Not present on the review record |
| Product rating/count aggregate | Available per offer (rating and review count), shown per seller in Daraz's box | Available on product and review pages |

This classification was based on the existing spiders and saved scrape output,
plus inspection of current public marketplace pages on 2026-09-14. PriceOye's
review DOM exposes `.review-box`, `.user-reivew-name`, `.rating-star`,
`.review-date`, `.user-reivew-description`, and `.verified-user`. No external
review ID, reviewer ID, helpful count, or seller identifier was present in a
review record. Daraz pages visibly contain review data, but the repository only
requests category-list JSON and contains no supported detail/review endpoint or
saved response from which a reliable parser can be built. Daraz extraction is
therefore intentionally not implemented.

## Persistent schema

`raw_reviews` belongs to one `product_listing` and one `platform`. `seller_id`
is copied from that resolved listing and may be null. It stores the external
review ID when available, a SHA-256 fingerprint, reviewer signals, the 1–5
rating, optional text, review time, optional verified/helpful signals, source
URL, bounded raw metadata, and timestamps.

Database constraints enforce a 1–5 rating, non-negative helpful count, a
64-character SHA-256 fingerprint, valid foreign keys, unique
`(platform_id, external_review_id)`, and unique
`(platform_id, review_fingerprint)`.

## Identity and normalization

When `external_review_id` exists, identity is the SHA-256 digest of the
platform and that ID. Otherwise the digest is built from the platform, external
listing ID, reviewer ID/name, rating, normalized review text, and normalized
review timestamp. JSON keys and separators are canonicalized before hashing;
Python's randomized `hash()` is never used.

Text normalization removes HTML markup, decodes character references, collapses
Unicode whitespace, and retains case, punctuation, emoji, and wording. Empty
text becomes null, so rating-only records are valid. Dates are stored in UTC;
date-only marketplace values use UTC midnight and retain day-level meaning.
Identifiers receive whitespace normalization only. Payload metadata is bounded
to 30 keys and 8,000 serialized characters; review text is limited to 10,000
characters.

## Secure ingestion

`POST /api/v1/internal/acquisition/reviews` uses the existing
`X-Ingestion-Key`. A request supplies `platform_code`, the marketplace's
`external_listing_id`, `source_url`, and 1–100 reviews. The backend resolves the
exact `(platform, external listing ID)` pair. It rejects an unknown listing and
never title-matches or accepts a caller-supplied seller ID. All inserts in the
batch commit atomically. Repeated records return `duplicate` and do not create
additional rows.

PriceOye requests the proven `<product URL>/reviews` page after emitting the
listing, parses its server-rendered review records, and emits a separate review
batch acquisition item. `MAX_REVIEWS_PER_LISTING` defaults to 50 and is capped
at the API maximum of 100. The visible `Show More` control does not expose a
documented stable request contract in this project, so the collector does not
guess pagination parameters; it collects the bounded server-rendered records.

PriceOye prints its own reply to a review inside the same review box
(`.review-reply-wrapper`), with the same `user-reivew-description` class as
the customer's text. The spider takes only the customer's text as
`review_text` and keeps the reply in `raw_metadata.store_reply`, so the reply
never counts as review wording. Before 2 Dec 2026 the two were joined: 442
stored reviews carried a template reply ("Dear Valued Customer, ...") that the
fake-review checks read as copied, generated text. `python -m
scripts.strip_store_replies` repaired those rows (dry run first, then
`--apply`).

PriceOye also shows one review with a date one to three days apart on
different crawls. Because the date is part of the fallback fingerprint, each
shift used to store the review again (54 copies on 2 Dec 2026), which
review-risk then flagged as exact copies. Ingestion now treats a review with
the same listing, reviewer name (any case), rating and text, dated within
three days of a stored one, as that stored review. `python -m
scripts.merge_repeated_reviews` merged the old copies, keeping the oldest
row. Run `python -m scripts.reanalyze_reviews --apply` after either script.

Each PriceOye review shows five star images: filled stars are `stars.svg`,
empty ones `lightstar.svg`. Until 3 Dec 2026 the parser counted all five, so
every PriceOye review was stored as 5 stars (4,133 of 4,133). The parser now
counts filled stars and marks the review `raw_metadata.rating_source =
"filled_stars"`. Stored rows without that mark are corrected by ingestion
itself: when the fixed parser delivers the same review (same listing,
reviewer, text, date within three days), the stored row keeps its id and
gets the new rating, fingerprint and `rating_corrected_from`. So the next
PriceOye crawl repairs a database without a separate script; until then,
PriceOye review ratings, and the rating signals of review-risk, are not
reliable.

Review parsing, fetching, validation/ingestion, and unresolved-listing failures
flow through the existing scrape-run/error system as `review_parse_error`,
`review_fetch_error`, `review_validation_failure`,
`review_ingestion_failure`, or `review_listing_unresolved`. A review batch is
counted once as either ingested or failed.

## Read API

Authenticated application users can call:

`GET /api/v1/products/{product_id}/reviews?page=1&page_size=20`

An optional `listing_id` limits the response to one listing that belongs to the
product, and an optional `platform_code` (`daraz`, `priceoye`, ...) to one
store's reviews; total, average and distribution then describe that store
only. The product page asks for each store separately, so a store with
hundreds of reviews cannot push another store's off the first page. The response includes persisted reviews, total, pagination, arithmetic
average rating, and a 1–5 distribution. It deliberately contains no sentiment,
fake/genuine/suspicious label, probability, or trust score.

## Known limitations

- Daraz reviews are read only through the proxy pool (`docs/proxy-rotation.md`);
  without proxies Daraz closes its review service to VEXTRO. Daraz masks
  reviewer names, and its guided review form adds "Content:", "Subcategory:"
  and "Depth:" to the text, which the spider removes
  (`scripts/strip_daraz_review_labels.py` repaired the reviews stored before).
- The product page loads the newest 100 reviews of each store; its counts and
  review-risk figures cover all of a store's reviews.
- PriceOye exposes no review/reviewer IDs in the inspected DOM, so fallback
  identity is required. A marketplace edit to the reviewer name, rating or
  text can appear as a new review because no immutable source ID exists (a
  date shift of up to three days is recognised).
- PriceOye helpful counts and seller identity are unavailable. Seller
  association is present only when the already-resolved listing has a seller.
- Only the server-rendered PriceOye review batch is collected; the undocumented
  client-side `Show More` transport is not automated.
