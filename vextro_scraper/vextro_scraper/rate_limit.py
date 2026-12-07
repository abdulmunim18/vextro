"""Wait as long as a store asks before trying again.

A store that answers 429 (too many requests) or 503 usually sends
``Retry-After``: how many seconds to wait. Scrapy's own retry ignores it and
tries again after the normal one-second delay, three times in a few seconds,
which keeps the limit in place. On 2-3 Dec 2026 that turned every appliance
crawl of Friends Home, Jalal and Telemart into "0 items, failed".

This middleware waits the stated time (default 60 s, at most
``RATE_LIMIT_MAX_WAIT``) without blocking other stores' requests, retries at
most ``RATE_LIMIT_MAX_RETRIES`` times, and afterwards keeps at least
``RATE_LIMIT_COOLDOWN_DELAY`` seconds between requests to that store. It
never changes who the request comes from; if the store keeps refusing, the
page fails and the run reports it.
"""

from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from scrapy.utils.defer import maybe_deferred_to_future
from twisted.internet import reactor
from twisted.internet.task import deferLater

RATE_LIMIT_STATUSES = (429, 503)


def retry_after_seconds(
    value: bytes | str | None,
    *,
    default: float,
    maximum: float,
    now: datetime | None = None,
) -> float:
    """Seconds to wait for a Retry-After value (seconds or HTTP date)."""

    if isinstance(value, bytes):
        value = value.decode('latin-1', 'ignore')
    text = (value or '').strip()
    seconds = default
    if text.isdigit():
        seconds = float(text)
    elif text:
        try:
            moment = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            moment = None
        if moment is not None:
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            seconds = (moment - (now or datetime.now(timezone.utc))).total_seconds()
    return min(max(seconds, 1.0), maximum)


class RetryAfterMiddleware:
    def __init__(self, crawler, *, max_retries: int, default_wait: float, max_wait: float, cooldown_delay: float):
        self.crawler = crawler
        self.max_retries = max_retries
        self.default_wait = default_wait
        self.max_wait = max_wait
        self.cooldown_delay = cooldown_delay

    @classmethod
    def from_crawler(cls, crawler):
        settings = crawler.settings
        return cls(
            crawler,
            max_retries=settings.getint('RATE_LIMIT_MAX_RETRIES', 3),
            default_wait=settings.getfloat('RATE_LIMIT_DEFAULT_WAIT', 60),
            max_wait=settings.getfloat('RATE_LIMIT_MAX_WAIT', 180),
            cooldown_delay=settings.getfloat('RATE_LIMIT_COOLDOWN_DELAY', 5),
        )

    async def wait(self, seconds: float) -> None:
        await maybe_deferred_to_future(deferLater(reactor, seconds, lambda: None))

    def slow_down(self, request) -> None:
        downloader = getattr(getattr(self.crawler, 'engine', None), 'downloader', None)
        slot = getattr(downloader, 'slots', {}).get(request.meta.get('download_slot'))
        if slot is not None:
            slot.delay = max(slot.delay, self.cooldown_delay)

    async def process_response(self, request, response, spider=None):
        if response.status not in RATE_LIMIT_STATUSES or request.meta.get('dont_retry'):
            return response

        stats = self.crawler.stats
        stats.inc_value(f'vextro/rate_limited/{response.status}')
        attempt = request.meta.get('rate_limit_retries', 0) + 1
        if attempt > self.max_retries:
            stats.inc_value('vextro/rate_limited/gave_up')
            return response

        seconds = retry_after_seconds(
            response.headers.get('Retry-After'),
            default=self.default_wait,
            maximum=self.max_wait,
        )
        self.crawler.spider.logger.warning(
            'Store answered %s for %s; waiting %.0f s as it asked (retry %d of %d).',
            response.status,
            request.url,
            seconds,
            attempt,
            self.max_retries,
        )
        self.slow_down(request)
        await self.wait(seconds)
        stats.inc_value('vextro/rate_limited/retried')
        retry = request.replace(dont_filter=True)
        retry.meta['rate_limit_retries'] = attempt
        return retry
