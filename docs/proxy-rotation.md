# Proxy rotation (Module 1, requirement R04)

Every request the scrapers send to a store can leave through a pool of
proxies instead of the machine's own internet address. When a store blocks
one address, or a proxy stops answering, the request is sent again through
another proxy and the crawl continues. Each crawl's per-proxy numbers are
stored with its run and shown on the admin Data Warehouse page.

## How a request flows

```
Spider asks for a page
  -> ProxyRotationMiddleware picks the next free proxy for that store
     (round robin) and sets its browser User-Agent
  -> Scrapy's HttpProxyMiddleware sends the request through that proxy
  -> Store answers
       200            -> proxy marked successful, page goes to the spider
       403/429/503 or the Daraz anti-bot page
                      -> proxy rests for THAT store only, request re-sent
                         through another proxy at once
       407            -> proxy credentials refused, proxy disabled for the run
       timeout/refused-> proxy rests for every store, request re-sent
  -> Crawl ends -> monitoring.py sends the pool's numbers with the run
  -> Backend stores them in scrape_runs.proxy_stats (passwords masked)
  -> Admin > Data Warehouse > "Proxy Pool" card
```

| Part | File |
|---|---|
| Proxy list, choice of proxy, rest times, statistics | `vextro_scraper/vextro_scraper/proxy_pool.py` |
| Rotation inside Scrapy (request, response, error) | `vextro_scraper/vextro_scraper/proxy_rotation.py` |
| Check every proxy and show its exit IP | `vextro_scraper/vextro_scraper/proxy_check.py` |
| Settings read from `vextro_scraper/.env` | `vextro_scraper/vextro_scraper/local_env.py`, `settings.py` |
| Numbers sent when a crawl ends | `vextro_scraper/vextro_scraper/monitoring.py` |
| Stored per run | `scrape_runs.proxy_stats` (migration `e5b1c7d93a20`) |
| Admin API | `GET /api/v1/warehouse/proxy-pool` (admin only) |
| Admin panel | `frontend/src/components/ProxyPoolPanel.jsx` |

## Rules the pool follows

- **Rotation:** round robin by default (`PROXY_STRATEGY=random` or
  `least_used` are also available). With `PROXY_SLOT_PER_PROXY=true` the
  per-store delay applies per (store, proxy), so ten proxies crawl a store
  about ten times as fast as one connection.
- **Blocked by a store:** the proxy rests for that store only, 30 s for the
  first block and twice as long for each further block in a row (at most
  10 minutes); a longer `Retry-After` from the store wins. A successful
  request resets the count. The same proxy keeps serving other stores.
- **Proxy failure:** timeout or refused connection rests the proxy for every
  store, doubling the same way. A request through a proxy gives up after
  `PROXY_DOWNLOAD_TIMEOUT` seconds (40) instead of Scrapy's 180.
- **Attempts:** a request is sent at most `PROXY_MAX_ATTEMPTS` times (5). After
  that the last answer goes to the existing Retry-After handling and the
  spider's error handling, as before proxies existed.
- **Every proxy resting for a store:** the request waits for the first one to
  come back (at most `PROXY_MAX_WAIT`, 300 s), otherwise it is dropped and
  counted as `all_proxies_blocked` in the run's error summary.
- **User agent:** each proxy keeps one current browser User-Agent for the
  whole run, so a store sees one consistent browser per address.
- **Captchas are not solved.** An address that only gets challenge pages is
  rested and the others carry on.
- **robots.txt:** read only when `ROBOTSTXT_OBEY=true` (default `false`).
- **Off switch:** `PROXY_ENABLED=false` sends everything from the machine's
  own connection, exactly as before.

## Setting it up on a machine

1. Get proxies from a provider. VEXTRO was tested with Webshare's free plan
   (10 datacenter proxies). Download the list; each line looks like
   `host:port:username:password`. `http://user:pass@host:port` lines work too.
2. Save the file outside git, for example
   `vextro-fix\.run_logs\proxies.txt` (`.run_logs` is not committed).
3. Create `vextro_scraper\.env` (gitignored; see `vextro_scraper\.env.example`):

   ```env
   PROXY_ENABLED=true
   PROXY_LIST_FILE=D:/path/to/vextro-fix/.run_logs/proxies.txt
   ```

   Manual crawls, the scheduler and the scheduler started by the API all
   read this file. A value set in the terminal wins over the file.
4. Check the proxies:

   ```powershell
   cd vextro_scraper
   ..\backend\.venv\Scripts\python.exe -m vextro_scraper.proxy_check
   ```

   Expected: one row per proxy with `OK` and its exit IP, ending with
   `10 of 10 working, 10 different exit IP(s).` Exit code 0 when at least
   one works, 1 when none does, 2 when the list is malformed. Passwords are
   shown as `***`. The scheduler prints the same table when it starts.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `PROXY_ENABLED` | `false` | Use the pool at all |
| `PROXY_LIST` / `PROXY_LIST_FILE` | empty | Proxies, comma separated / one per line |
| `PROXY_STRATEGY` | `round_robin` | `round_robin`, `random`, `least_used` |
| `PROXY_INCLUDE_DIRECT` | `false` | Add the machine's own connection to the pool |
| `PROXY_SLOT_PER_PROXY` | `true` | Delay and concurrency per (store, proxy) |
| `PROXY_BLOCK_STATUSES` | `403,429,503` | Answers that mean "blocked" |
| `PROXY_BLOCK_MARKERS` | `punish,waf_block,_____tmd_____` | Text in the URL or page start that means an anti-bot page |
| `PROXY_MAX_ATTEMPTS` | `5` | Sends per request |
| `PROXY_COOLDOWN_BASE` / `PROXY_COOLDOWN_MAX` | `30` / `600` | First rest / longest rest, seconds |
| `PROXY_MAX_WAIT` | `300` | Longest wait when every proxy rests for a store |
| `PROXY_DOWNLOAD_TIMEOUT` | `40` | Seconds before a proxied request is given up |
| `USER_AGENT_ROTATION` | `true` | One browser User-Agent per proxy |
| `PROXY_CHECK_URL` | `https://icanhazip.com/` | IP echo service used by `proxy_check` |
| `ROBOTSTXT_OBEY` | `false` | Read robots.txt before requesting |

## Measured results

`priceoye_tablets`, 12 Dec 2026 (run #361), 10 Webshare proxies:

- 243 items found, 238 stored, 192 listings updated, 23 price changes; 47 s.
- 172 requests: 170 succeeded through 10 different exit IPs, 0 proxy errors.
- PriceOye blocked one address (`64.137.10.153`) twice with HTTP 403; it was
  rested for PriceOye (30 s, then 60 s) and the other nine carried the crawl.
- Three proxies averaged 7 to 8 s per page, the others 1.5 to 2 s.

The first proxied run (10 Dec, run #360) took 22 minutes. It ran while a
full crawl shared the same backend, Scrapy still waited 180 s on a proxy
that did not answer, and the blocked address was retried every 30 s. The
later fixes (doubling block rest, 40 s timeout) are in commit `bbd006b`.
These causes were not measured one by one.

## Known limits

- **Some networks block proxy requests to certain sites.** On the
  development laptop's home Wi-Fi and a mobile hotspot, any proxied request
  for `api.ipify.org` was reset by the network, which made every proxy look
  dead. Other sites, including the stores, worked. `proxy_check` therefore
  uses `icanhazip.com`. If every proxy fails, try `proxy_check` with
  `PROXY_CHECK_URL=https://ipv4.webshare.io/` before blaming the proxies.
- Free datacenter proxies can be slow or already banned by a store, as the
  PriceOye 403 above shows. More or residential proxies help with Daraz.
- Daraz review collection is requested again now that robots.txt is not
  read, but it has not yet been tested through the proxies.

## Viva answer (short)

"The acquisition layer sends requests through a rotating proxy pool, each
proxy with its own browser user agent. When a store blocks an address it is
rested for that store only, with a rest that doubles on repeated blocks, and
the request moves to the next proxy at once, so a crawl finishes even when
individual addresses are banned. Every run stores per-proxy results, which
the admin Data Warehouse page shows."
