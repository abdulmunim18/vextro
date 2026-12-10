"""Send every request through the proxy pool and rotate away from blocks.

``ProxyRotationMiddleware`` sits at 740, before Scrapy's HttpProxyMiddleware
(750), which turns ``user:pass@`` in the proxy URL into the
Proxy-Authorization header.

* Request: the next free proxy for that store is put in ``meta['proxy']``
  with the proxy's own User-Agent. With ``PROXY_SLOT_PER_PROXY`` each
  (store, proxy) pair gets its own download slot, so the per-store delay
  applies per IP address and more proxies mean a faster crawl.
* Block (403/429/503 or an anti-bot page): the proxy rests for that store
  (as long as Retry-After asks, if sent) and the request is sent again
  through another proxy at once.
* Proxy error (timeout, refused connection): the proxy rests everywhere and
  the request moves on. 407 (credentials refused) disables the proxy.
* After ``PROXY_MAX_ATTEMPTS`` sends the last answer is passed on as it is,
  so the existing Retry-After and spider error handling still apply.
* When every proxy rests for a store, the request waits for the first one to
  come back, at most ``PROXY_MAX_WAIT`` seconds; otherwise it is dropped as
  ``all_proxies_blocked``.

``PROXY_ENABLED=false`` (the default) leaves the crawl as it was: requests go
out from the machine's own connection.
"""

from __future__ import annotations

import logging
import time
from urllib.parse import urlsplit

from scrapy import signals
from scrapy.exceptions import IgnoreRequest, NotConfigured
from scrapy.utils.defer import maybe_deferred_to_future
from twisted.internet import reactor
from twisted.internet.task import deferLater

from vextro_scraper.proxy_pool import ProxyPool
from vextro_scraper.rate_limit import retry_after_seconds

logger = logging.getLogger(__name__)

ALL_PROXIES_BLOCKED = 'all_proxies_blocked'
# Daraz serves its anti-bot page with HTTP 200 under /_____tmd_____/punish.
DEFAULT_BLOCK_MARKERS = 'punish,waf_block,_____tmd_____'


def store_of(url: str) -> str:
    host = (urlsplit(url).hostname or '').lower()
    return host[4:] if host.startswith('www.') else host


def _csv(value) -> list[str]:
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [part.strip() for part in str(value or '').split(',') if part.strip()]


class ProxyRotationMiddleware:
    def __init__(self, crawler, pool: ProxyPool):
        settings = crawler.settings
        self.crawler = crawler
        self.pool = pool
        self.block_statuses = {int(code) for code in _csv(settings.get('PROXY_BLOCK_STATUSES', '403,429,503'))}
        self.block_markers = [
            m.lower() for m in _csv(settings.get('PROXY_BLOCK_MARKERS', DEFAULT_BLOCK_MARKERS))
        ]
        self.max_attempts = max(settings.getint('PROXY_MAX_ATTEMPTS', 5), 1)
        self.max_wait = settings.getfloat('PROXY_MAX_WAIT', 300)
        self.slot_per_proxy = settings.getbool('PROXY_SLOT_PER_PROXY', True)
        # Scrapy's own limit is 180 s; a proxy that has not answered by
        # this time is treated as failed and the next one is tried.
        self.download_timeout = settings.getfloat('PROXY_DOWNLOAD_TIMEOUT', 40)

    @classmethod
    def from_crawler(cls, crawler):
        if not crawler.settings.getbool('PROXY_ENABLED', False):
            raise NotConfigured('proxy rotation is off (PROXY_ENABLED=false)')
        pool = ProxyPool.from_settings(crawler.settings)
        instance = cls(crawler, pool)
        crawler.vextro_proxy_pool = pool
        crawler.signals.connect(instance.spider_closed, signal=signals.spider_closed)
        logger.info(
            'Proxy rotation on: %d member(s), strategy %s: %s',
            len(pool.proxies),
            pool.strategy,
            ', '.join(f'{p.id}={p.masked_url}' for p in pool.proxies),
        )
        return instance

    async def wait(self, seconds: float) -> None:
        await maybe_deferred_to_future(deferLater(reactor, seconds, lambda: None))

    def _inc(self, key: str) -> None:
        self.crawler.stats.inc_value(f'vextro/proxy/{key}')

    async def process_request(self, request, spider=None):
        if request.meta.get('dont_rotate_proxy'):
            return None
        store = store_of(request.url)
        proxy = self.pool.next(store)
        if proxy is None:
            seconds = self.pool.seconds_until_free(store)
            if seconds is not None and seconds <= self.max_wait:
                logger.warning('Every proxy is resting for %s; waiting %.0f s.', store, seconds)
                await self.wait(seconds)
                proxy = self.pool.next(store)
        if proxy is None:
            self._inc(ALL_PROXIES_BLOCKED)
            raise IgnoreRequest(f'{ALL_PROXIES_BLOCKED}: no proxy can reach {store} now')

        request.meta['proxy'] = proxy.url
        request.meta['vextro_proxy_id'] = proxy.id
        request.meta['vextro_proxy_started'] = time.monotonic()
        if self.download_timeout > 0:
            current = request.meta.get('download_timeout')
            request.meta['download_timeout'] = min(current, self.download_timeout) if current else self.download_timeout
        if self.slot_per_proxy:
            request.meta['download_slot'] = f'{store}|{proxy.id}'
            request.meta['vextro_proxy_slot'] = True
        if proxy.user_agent:
            request.headers['User-Agent'] = proxy.user_agent
        self._inc(f'{proxy.id}/requests')
        return None

    def _is_blocked(self, response) -> bool:
        if response.status in self.block_statuses:
            return True
        if not self.block_markers:
            return False
        url = response.url.lower()
        if any(marker in url for marker in self.block_markers):
            return True
        try:
            head = response.text[:2000].lower()
        except AttributeError:  # binary response
            return False
        if head.lstrip().startswith(('{', '[')):
            return False
        return any(marker in head for marker in self.block_markers)

    def _resend(self, request, reason: str):
        """The same request through another proxy, or None when out of attempts."""

        attempts = request.meta.get('proxy_attempts', 0) + 1
        if attempts >= self.max_attempts:
            self._inc('gave_up')
            logger.warning('Giving up rotating %s after %d sends (%s).', request.url, attempts, reason)
            return None
        retry = request.replace(dont_filter=True)
        retry.meta['proxy_attempts'] = attempts
        for key in ('proxy', 'vextro_proxy_id', 'vextro_proxy_started'):
            retry.meta.pop(key, None)
        if retry.meta.pop('vextro_proxy_slot', False):
            retry.meta.pop('download_slot', None)
        self._inc('rotated')
        return retry

    def process_response(self, request, response, spider=None):
        proxy = self.pool.get(request.meta.get('vextro_proxy_id'))
        if proxy is None:
            return response
        store = store_of(request.url)

        if response.status == 407:
            self.pool.disable(proxy)
            self._inc(f'{proxy.id}/disabled')
            logger.error('Proxy %s refused its credentials (407); not used again this run.', proxy.masked_url)
            return self._resend(request, '407') or response

        if self._is_blocked(response):
            header = response.headers.get('Retry-After')
            seconds = None
            if header:
                seconds = retry_after_seconds(header, default=self.pool.cooldown_base, maximum=self.pool.cooldown_max)
            rest = self.pool.mark_blocked(proxy, store, seconds)
            self._inc(f'{proxy.id}/blocks')
            logger.info(
                '%s blocked proxy %s (HTTP %s); resting it there for %.0f s.',
                store,
                proxy.id,
                response.status,
                rest,
            )
            return self._resend(request, f'blocked {response.status}') or response

        started = request.meta.get('vextro_proxy_started')
        latency_ms = (time.monotonic() - started) * 1000 if started else 0.0
        self.pool.mark_success(proxy, latency_ms, store)
        self._inc(f'{proxy.id}/successes')
        return response

    def process_exception(self, request, exception, spider=None):
        proxy = self.pool.get(request.meta.get('vextro_proxy_id'))
        if proxy is None or isinstance(exception, IgnoreRequest):
            return None
        rest = self.pool.mark_failure(proxy)
        self._inc(f'{proxy.id}/failures')
        logger.info(
            'Proxy %s failed (%s); resting it for %.0f s.',
            proxy.id,
            type(exception).__name__,
            rest,
        )
        # None lets Scrapy's RetryMiddleware handle the error as before.
        return self._resend(request, type(exception).__name__)

    def spider_closed(self, spider, reason):
        for row in self.pool.stats():
            logger.info('Proxy pool: %s', row)
