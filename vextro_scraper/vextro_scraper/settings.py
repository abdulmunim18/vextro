import os

from vextro_scraper.local_env import load_local_env

# vextro_scraper/.env, so every way of starting a crawl gets the same settings.
load_local_env()

# Scrapy settings for vextro_scraper project
#
# For simplicity, this file contains only settings considered important or
# commonly used. You can find more settings consulting the documentation:
#
#     https://docs.scrapy.org/en/latest/topics/settings.html
#     https://docs.scrapy.org/en/latest/topics/downloader-middleware.html
#     https://docs.scrapy.org/en/latest/topics/spider-middleware.html

BOT_NAME = "vextro_scraper"

SPIDER_MODULES = ["vextro_scraper.spiders"]
NEWSPIDER_MODULE = "vextro_scraper.spiders"

ADDONS = {}


# Crawl responsibly by identifying yourself (and your website) on the user-agent
#USER_AGENT = "vextro_scraper (+http://www.yourdomain.com)"

def _env_flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


# robots.txt is read only when ROBOTSTXT_OBEY=true in the environment.
ROBOTSTXT_OBEY = _env_flag("ROBOTSTXT_OBEY", "false")

# Concurrency and throttling settings
#CONCURRENT_REQUESTS = 16
CONCURRENT_REQUESTS_PER_DOMAIN = 1
DOWNLOAD_DELAY = 1

# Disable cookies (enabled by default)
#COOKIES_ENABLED = False

# Disable Telnet Console (enabled by default)
#TELNETCONSOLE_ENABLED = False

# Override the default request headers:
#DEFAULT_REQUEST_HEADERS = {
#    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
#    "Accept-Language": "en",
#}

# Enable or disable spider middlewares
# See https://docs.scrapy.org/en/latest/topics/spider-middleware.html
#SPIDER_MIDDLEWARES = {
#    "vextro_scraper.middlewares.VextroScraperSpiderMiddleware": 543,
#}

# Enable or disable downloader middlewares
# See https://docs.scrapy.org/en/latest/topics/downloader-middleware.html
#DOWNLOADER_MIDDLEWARES = {
#    "vextro_scraper.middlewares.VextroScraperDownloaderMiddleware": 543,
#}
# 429/503 wait for the store's Retry-After (vextro_scraper/rate_limit.py).
# It sits after RetryMiddleware (550) so it sees those answers first, and
# RetryMiddleware no longer retries them at the normal delay.
#
# With proxy rotation on, ProxyRotationMiddleware (740) sees a block first
# and re-sends the request through another proxy; only when every attempt
# was blocked does RetryAfterMiddleware wait as the store asked.
DOWNLOADER_MIDDLEWARES = {
    "vextro_scraper.rate_limit.RetryAfterMiddleware": 560,
    "vextro_scraper.proxy_rotation.ProxyRotationMiddleware": 740,
}

# Proxy rotation (vextro_scraper/proxy_rotation.py). Off by default: the
# crawl then uses this machine's own connection as before.
PROXY_ENABLED = _env_flag("PROXY_ENABLED", "false")
# http://user:pass@host:port, comma separated, and/or a file with one per line.
PROXY_LIST = os.getenv("PROXY_LIST", "")
PROXY_LIST_FILE = os.getenv("PROXY_LIST_FILE", "")
PROXY_STRATEGY = os.getenv("PROXY_STRATEGY", "round_robin")
# Also use this machine's own connection as one member of the pool.
PROXY_INCLUDE_DIRECT = _env_flag("PROXY_INCLUDE_DIRECT", "false")
# Delay and concurrency apply per (store, proxy), so more proxies crawl faster.
PROXY_SLOT_PER_PROXY = _env_flag("PROXY_SLOT_PER_PROXY", "true")
PROXY_BLOCK_STATUSES = os.getenv("PROXY_BLOCK_STATUSES", "403,429,503")
# Text in the URL or the start of an HTML page that means "anti-bot page".
# Daraz serves its challenge with HTTP 200 under /_____tmd_____/punish.
PROXY_BLOCK_MARKERS = os.getenv("PROXY_BLOCK_MARKERS", "punish,waf_block,_____tmd_____")
PROXY_MAX_ATTEMPTS = int(os.getenv("PROXY_MAX_ATTEMPTS", "5"))
PROXY_COOLDOWN_BASE = float(os.getenv("PROXY_COOLDOWN_BASE", "30"))
PROXY_COOLDOWN_MAX = float(os.getenv("PROXY_COOLDOWN_MAX", "600"))
PROXY_MAX_WAIT = float(os.getenv("PROXY_MAX_WAIT", "300"))
# Seconds a request through a proxy may take before the next proxy is tried.
PROXY_DOWNLOAD_TIMEOUT = float(os.getenv("PROXY_DOWNLOAD_TIMEOUT", "40"))
USER_AGENT_ROTATION = _env_flag("USER_AGENT_ROTATION", "true")
# python -m vextro_scraper.proxy_check asks this IP echo service through
# every proxy; the scheduler does the same when it starts.
PROXY_CHECK_URL = os.getenv("PROXY_CHECK_URL", "https://icanhazip.com/")
PROXY_CHECK_TIMEOUT = float(os.getenv("PROXY_CHECK_TIMEOUT", "15"))
RETRY_HTTP_CODES = [500, 502, 504, 522, 524, 408]
RATE_LIMIT_MAX_RETRIES = 3
RATE_LIMIT_DEFAULT_WAIT = 60
RATE_LIMIT_MAX_WAIT = 180
RATE_LIMIT_COOLDOWN_DELAY = 5

# Enable or disable extensions
# See https://docs.scrapy.org/en/latest/topics/extensions.html
EXTENSIONS = {
    "vextro_scraper.monitoring.ScrapeMonitoringExtension": 500,
}

# Configure item pipelines
# See https://docs.scrapy.org/en/latest/topics/item-pipeline.html
ITEM_PIPELINES = {
    # Runs first (300) to format strings and numbers
    "vextro_scraper.pipelines.VextroCleaningPipeline": 300,
    # Runs second (400) to send the clean data to FastAPI
    "vextro_scraper.pipelines.VextroApiIngestionPipeline": 400,
}

# Enable and configure the AutoThrottle extension (disabled by default)
# See https://docs.scrapy.org/en/latest/topics/autothrottle.html
#AUTOTHROTTLE_ENABLED = True
# The initial download delay
#AUTOTHROTTLE_START_DELAY = 5
# The maximum download delay to be set in case of high latencies
#AUTOTHROTTLE_MAX_DELAY = 60
# The average number of requests Scrapy should be sending in parallel to
# each remote server
#AUTOTHROTTLE_TARGET_CONCURRENCY = 1.0
# Enable showing throttling stats for every response received:
#AUTOTHROTTLE_DEBUG = False

# Enable and configure HTTP caching (disabled by default)
# See https://docs.scrapy.org/en/latest/topics/downloader-middleware.html#httpcache-middleware-settings
#HTTPCACHE_ENABLED = True
#HTTPCACHE_EXPIRATION_SECS = 0
#HTTPCACHE_DIR = "httpcache"
#HTTPCACHE_IGNORE_HTTP_CODES = []
#HTTPCACHE_STORAGE = "scrapy.extensions.httpcache.FilesystemCacheStorage"

# Set settings whose default value is deprecated to a future-proof value
FEED_EXPORT_ENCODING = "utf-8"

# Secure FastAPI acquisition integration. The ingestion key intentionally has
# no default so a crawl cannot deliver data without explicit authentication.
# Scheduled crawls use INFO. DEBUG also writes every scraped item, which is
# about 30 MB for each full crawl.
LOG_LEVEL = os.getenv("VEXTRO_SCRAPE_LOG_LEVEL", "DEBUG")

VEXTRO_API_URL = os.getenv(
    "VEXTRO_API_URL",
    "http://127.0.0.1:8000",
)
INGESTION_API_KEY = os.getenv("INGESTION_API_KEY")
VEXTRO_API_TIMEOUT = float(
    # A full crawl delivers thousands of items; a five-second limit dropped
    # listings whenever the backend was briefly busy.
    os.getenv("VEXTRO_API_TIMEOUT", "20"),
)
VEXTRO_INGESTION_BATCH_SIZE = int(
    os.getenv("VEXTRO_INGESTION_BATCH_SIZE", "25")
)
VEXTRO_SCRAPE_TRIGGER = os.getenv(
    "VEXTRO_SCRAPE_TRIGGER",
    "manual",
)
# PriceOye paginates its catalog with ?page=N and publishes several
# hundred phones. The crawl walks pages until one comes back empty; this is
# the safety stop so a marketplace change cannot produce an endless crawl.
PRICEOYE_MAX_CATALOG_PAGES = int(
    os.getenv("PRICEOYE_MAX_CATALOG_PAGES", "40")
)

MAX_REVIEWS_PER_LISTING = int(
    os.getenv("MAX_REVIEWS_PER_LISTING", "50")
)

# Daraz publishes reviews through its own JSON API, one request per listing.
# Only listings that advertise reviews are fetched, and the per-run ceiling
# keeps a 2000-item catalog crawl from turning into thousands of extra
# requests. Set DARAZ_REVIEWS_ENABLED=false to skip review collection.
DARAZ_REVIEWS_ENABLED = os.getenv(
    "DARAZ_REVIEWS_ENABLED",
    "true",
).strip().lower() in {"1", "true", "yes", "on"}
MAX_REVIEW_LISTINGS_PER_RUN = int(
    os.getenv("MAX_REVIEW_LISTINGS_PER_RUN", "150")
)
