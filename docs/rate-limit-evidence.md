# Crawl pacing and rate-limit evidence (R05)

Measured on 3 Dec 2026 with two short crawls whose item pipelines were off
(nothing was written to the database), logged at DEBUG level and read with
`vextro_scraper/tools/request_timing.py`.

    scrapy crawl shophive_tvs -s LOG_LEVEL=DEBUG -s LOG_FILE=shophive.log -s "ITEM_PIPELINES={}" -s CLOSESPIDER_PAGECOUNT=30
    scrapy crawl telemart_tvs -s LOG_LEVEL=DEBUG -s LOG_FILE=telemart.log -s "ITEM_PIPELINES={}" -s CLOSESPIDER_PAGECOUNT=10
    python tools/request_timing.py shophive.log

## Normal pacing: Shophive TVs

- 6 requests, 179 products, 12.6 s in total, all HTTP 200.
- Gap between responses: min 2 s, median 2 s, max 3 s.
- Settings behind this: one request at a time per store
  (`CONCURRENT_REQUESTS_PER_DOMAIN = 1`) and `DOWNLOAD_DELAY = 1` (Scrapy
  randomises it between 0.5x and 1.5x), plus the response time itself.

## Store asks us to slow down: Telemart TVs

On this development machine's network Telemart answers its collection feeds
with HTTP 429 and `Retry-After: 60`.

- 17 requests in 203.8 s; 16 answers were 429.
- After each 429 the crawler waited the 60 s the store asked for, then
  retried: 12 retries (3 for each of 4 feed pages).
- After the third refusal of a page it gave up on that page
  (`vextro/rate_limited/gave_up = 4`) instead of trying again and again.
- The run's error summary names `rate_limited`, so the admin sees "the store
  limited us", not a broken parser, and the layout-change alert stays quiet.

Middleware: `vextro_scraper/rate_limit.py` (`RetryAfterMiddleware`,
at most 3 retries, waits capped at 180 s, then a 5 s delay for that store).
Tests: `tests/test_rate_limit.py`, `tests/test_request_timing.py`.
