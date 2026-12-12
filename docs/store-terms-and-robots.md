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

How VEXTRO crawls (since 10 Dec 2026):

- robots.txt is read only when `ROBOTSTXT_OBEY=true` is set; the default is
  `false`. Until 10 Dec it was always `True`, which refused the Daraz review
  API before any request was sent.
- The Daraz review API is therefore requested again when
  `DARAZ_REVIEWS_ENABLED=true` (the default). If Daraz answers with its
  anti-bot page three times in a run, the spider stops asking for reviews
  for the rest of that run and keeps collecting prices.
- Requests go through a rotating proxy pool when `PROXY_ENABLED=true`, each
  proxy with its own browser user agent; see `docs/proxy-rotation.md`.
  Without proxies every spider sends one desktop browser user agent.
- One request at a time per store, or per (store, proxy) with proxies
  (`CONCURRENT_REQUESTS_PER_DOMAIN = 1`), at least 1 second apart
  (`DOWNLOAD_DELAY = 1`; 1.5 to 2 s for some stores).
- On 429 or 503 with proxies on, the request moves to another proxy and the
  blocked one rests for that store. Without proxies, or when every proxy was
  refused, the crawler waits for the store's `Retry-After` (up to 180 s),
  retries at most 3 times, then slows that store down
  (`vextro_scraper/rate_limit.py`).
- No login, no account pages, no cart or checkout, no personal data of other
  users. Only public prices, specifications, images and public reviews.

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

- robots.txt allows every URL VEXTRO requests except the Daraz review API.
  VEXTRO no longer reads robots.txt by default, so that API is requested.
- Three stores' terms prohibit automated collection, separately from
  robots.txt. VEXTRO is an academic, non-commercial final-year project that
  reads public catalogue pages at a low rate. A commercial deployment would
  need each store's written permission or an official feed/affiliate API
  before collecting from Daraz, Telemart or Friends Home.
- The terms can change; re-check before any public release.
