# Module 6.6 data inspection

This describes the schema before module 6.6 added the `user_events` table; see
`MODULE_6_6_COMPLETION.md` for the current state.

No recommender was trained. No user activity was generated.

## Database connection

PostgreSQL 16 is running locally. Its host authentication is scram-sha-256.
`backend/.env` is not in this workspace, and `DB_PASSWORD` was not set, so
the live database was not queried. Row counts are therefore unknown. They
are not zero.

The Postgres logs on this machine, through 18 November 2026, do not mention
`vextro`. That does not prove the database is absent. It only means this
inspection did not see it in those logs.

The saved result is `ml/artifacts/personalization/inspection.json`.

## Schema

The application models define 39 tables. The catalog fields needed for a
product feature table are present:

| Requested field | Where it lives |
|---|---|
| User | `users` |
| Product | `canonical_products` |
| Category | `categories` |
| Brand | `brands` |
| Description | `canonical_products.description` |
| Specifications | `canonical_products.specifications`, plus variant RAM, storage, color, and `variant_attributes` |
| Price | `product_listings.current_price` and `currency` |

A product can have more than one listing price. The feature table should
keep the listing currency with the price. The model default for that
currency is PKR. This inspection did not read any stored prices.

The shopping assistant already ranks catalog rows by the filters in a
question, using the lowest listing price and the best listing rating. That
is a catalog query. It is not a model trained on user behavior.

## Interactions that are not in the schema

The models and migrations do not define views, clicks, search history,
wishlist items, cart items, or consumer purchases. The planned tables
`user_events`, `user_preferences`, `watchlists`, `saved_comparisons`,
`saved_comparison_items`, and `recommendation_results` are also absent.

The API contract describes `GET /api/v1/watchlist` and
`GET /api/v1/recommendations`. Those routes are not implemented. The only
watchlist route is the SME competitor watchlist.

These existing tables are related and must stay labeled as what they are:

| Table | What a row means |
|---|---|
| `price_alerts` | A user saved a target price. |
| `sales_records` | A row from an SME sales import. It has a date and a quantity, and no consumer user id. |
| `raw_reviews` | A marketplace review. `reviewer_external_id` is not a VEXTRO account. |
| `community_opinions` | A guide-site opinion. The author is a display name. |
| `assistant_messages` | Text in an assistant conversation, not a search log. |
| `competitor_watchlists` | An organization monitoring a competitor listing. |

Because those event tables are absent, this report has no count of users who
interacted with products, no count of interactions, no unique user-product
pairs, no most-viewed product, and no most-purchased product. Computing
those numbers would require the rows.

## Public dataset

Amazon Reviews 2023, Cell Phones and Accessories, is the appropriate public
demonstration set. It is published by the McAuley Lab
(https://huggingface.co/datasets/McAuley-Lab/Amazon-Reviews-2023). Each
review has `user_id`, `parent_asin`, `timestamp`, `rating`, and
`verified_purchase`. Item metadata has a title, category, store name,
description, feature list, detail object, and price.

The dataset card lists 11.6 million users, 1.3 million items, and 20.8
million ratings for this category. Hugging Face lists the review file at
9.34 GB and the metadata file at 4,015,159,840 bytes. Those files were not
downloaded, so the published figures were not remeasured here.

The local file `ml/datasets/amazon_cell_phones/reviews.csv` cannot fill the
interaction table. It has 82,815 rows and the columns `asin`, `name`,
`rating`, `date`, `verified`, `title`, `body`, and `helpfulVotes`. There is
no user id. `name` is a display name: 8,812 values are "Amazon Customer",
6 are missing, and 55,972 distinct names remain. A repeated display name is
not one person.

## Difference from VEXTRO behavior

A row in the public file is an Amazon.com review, or a review the source
marks as a verified purchase. It is not a Daraz or PriceOye session, and it
is not a VEXTRO product view, click, search, wishlist addition, or cart
event. Its price, when present, is a US dollar amount. A model trained on
it would be a method proof. Its accuracy would not be VEXTRO accuracy.

The preparation code keeps that distinction. `source` is
`amazon_reviews_2023_cell_phones`. A review stays `review`. A true
`verified_purchase` flag becomes `verified_purchase`. Nothing is written as
a view or a click. A missing public file raises an error and does not create
replacement activity.

## Prepared shape

The product table is `product_id`, `product_name`, `category`, `brand`,
`description`, `specifications`, `price`, `currency`, and `source`. For the
public file, `brand` is the Amazon `store` field. An unparseable price stays
empty, and its currency stays empty.

The interaction table is `user_id`, `product_id`, `interaction_type`,
`timestamp`, and `source`. The user-item matrix is stored as coordinates,
user index, product index, and count. A dense matrix is not built.

`ml/personalization/prepare.py` holds that mapping. Seven tests passed,
including the schema check, the refusal to connect without a password, and
the refusal to invent events when the public files are missing.

## Suitability

The VEXTRO catalog schema is suitable for content-based product features
once the live database can be read. It is not sufficient for collaborative
filtering, because no consumer interaction history is stored.

The Amazon 2023 cell-phone category is suitable for a later method proof of
a user-item recommender with timestamps and product text. It is not suitable
as a stand-in for production VEXTRO behavior, and it was not loaded in this
step.
