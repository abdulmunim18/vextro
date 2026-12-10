import os

# Tests must not pick up a developer's vextro_scraper/.env (proxies, keys).
os.environ['VEXTRO_SCRAPER_ENV_FILE'] = ''
