# Stores: robots.txt and terms (checked 3 Dec 2026)

What each store's robots.txt says about the URLs VEXTRO requests, and what
its published terms say about automated access. Checked with Scrapy's own
robots parser (Protego) against the same user agent the spiders send.

## robots.txt against the URLs VEXTRO requests

| Store | URL pattern VEXTRO requests | robots.txt verdict |
|---|---|---|
| Daraz | `/<category>/?ajax=true&page=N` (listing pages) | Allowed |
| Daraz | `/products/...html` (product pages) | Allowed |
| Daraz | `my.daraz.pk/pdp/review/getReviewList` (review API) | **Disallowed** (`my.daraz.pk` disallows everything) |
| PriceOye | `/<category>?page=N`, product pages, `<product>/reviews` | Allowed (query strings are disallowed except `?page=`) |
| Shophive | `/<category>/<brand>?page=N`, product pages | Allowed (robots.txt is empty) |
| Telemart, Jalal, Friends Home (Shopify) | `/collections/<c>/products.json`, `/products/<h>.json` | Allowed |

No store sets a `Crawl-delay` for the general user agent.

How VEXTRO follows this:

- `ROBOTSTXT_OBEY = True` for every spider; no spider overrides it.
- The Daraz review API is therefore refused before any request is sent.
  The Daraz spider logs that review collection is off for the run
  (`daraz_spider.py`, robots handling) and keeps collecting prices.
- One request at a time per store (`CONCURRENT_REQUESTS_PER_DOMAIN = 1`),
  at least 1 second apart (`DOWNLOAD_DELAY = 1`).
- On 429 or 503 the crawler waits for the store's `Retry-After` (up to 180 s),
  retries at most 3 times, then slows that store down
  (`vextro_scraper/rate_limit.py`).
- No login, no account pages, no cart or checkout, no personal data of other
  users. Only public prices, specifications, images and public reviews.
- The spiders send a desktop browser user agent string.

## Terms of use

| Store | Terms page | Clause on automated access |
|---|---|---|
| Daraz | `/terms-of-use/` | Lists data mining, robots and similar extraction tools among prohibited uses. |
| Telemart | `/policies/terms-of-service` | Prohibits robots, spiders, scraping and automated access. |
| Friends Home | `/policies/terms-of-service` | Prohibits using the service to spider, crawl or scrape. |
| Jalal Electronics | `/policies/terms-of-service` | No clause on automated access found. |
| PriceOye | `/terms-and-conditions` | No clause on automated access found. |
| Shophive | not found at `/terms-and-conditions` or `/terms-conditions` | Not checked. |

## What this means for the project

- robots.txt allows every URL VEXTRO requests, except the Daraz review API,
  which VEXTRO does not request.
- Three stores' terms prohibit automated collection, separately from
  robots.txt. VEXTRO is an academic, non-commercial final-year project that
  reads public catalogue pages at a low rate. A commercial deployment would
  need each store's written permission or an official feed/affiliate API
  before collecting from Daraz, Telemart or Friends Home.
- The terms can change; re-check before any public release.
