# Product list performance under concurrent users (R16)

Measured 3 Dec 2026 on the development laptop (4 CPU cores) with
`backend/scripts/load_test.py`: 20 simulated users at once, each requesting
four product-list pages 5 times (400 requests). The load generator, the
PostgreSQL server and a PriceOye review crawl ingesting through a second
backend all ran on the same machine, so these are pessimistic numbers.

    python -m scripts.load_test --users 20 --rounds 5

## Results

| Backend | Wall time | p50 page 1 | p95 page 1 | p95 other pages |
|---|---|---|---|---|
| Before (1 worker) | 22.0 s | 1,255 ms | 2,074 ms | 1.4 to 1.6 s |
| Sort fix (1 worker) | 19.7 s | 993 ms | 1,701 ms | 1.2 to 1.4 s |
| Sort + image fix (1 worker) | 11.1 s | 527 ms | 1,304 ms | 0.66 to 0.83 s |
| Sort + image fix (4 workers) | 8.3 s | 109 ms | 388 ms | 0.5 to 0.86 s |

A single request on an idle server takes about 80 to 100 ms.

## What was slow and what changed

1. **Relevance and price sorts** ran a correlated subquery per product
   (offer count, lowest price) over all ~3,900 products for every page:
   about 75 ms of SQL. They now aggregate available offers once and join
   the result (`list_products` in `product_catalog_repository.py`). The
   order of results is unchanged; checked on 11 sort and filter
   combinations x 4 pages against the old query.
2. **Images**: each list page loaded every image of its 20 products as ORM
   objects (890 on the first page) to show one picture per card. It now
   reads one image per product in a single `DISTINCT ON` query
   (`primary_image_urls`). API responses were compared with the previous
   server on 7 pages and are identical.
3. **One process**: a single uvicorn worker serialises the Python work of
   all users. The Docker image already runs `--workers 2`. For a demo on a
   laptop, start the API with `--workers 2` (or 4 on 4+ cores); with 4
   workers p50 dropped to about 100 ms.

Raw results: `.runtime/load_test_*.json` on the machine that ran them.
