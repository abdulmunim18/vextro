import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from scrapy.http import Request, Response
from scrapy.utils.test import get_crawler

from vextro_scraper import settings as project_settings
from vextro_scraper.rate_limit import RetryAfterMiddleware, retry_after_seconds


def test_retry_after_reads_seconds_dates_and_bounds() -> None:
    now = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)
    assert retry_after_seconds(b'60', default=30, maximum=180) == 60
    assert retry_after_seconds('Thu, 03 Dec 2026 10:02:00 GMT', default=30, maximum=180, now=now) == 120
    assert retry_after_seconds(None, default=30, maximum=180) == 30
    assert retry_after_seconds('soon', default=30, maximum=180) == 30
    assert retry_after_seconds('3600', default=30, maximum=180) == 180
    assert retry_after_seconds('0', default=30, maximum=180) == 1


def middleware(waits: list[float]) -> RetryAfterMiddleware:
    crawler = get_crawler(settings_dict={'RATE_LIMIT_MAX_RETRIES': 2})
    crawler.spider = SimpleNamespace(logger=SimpleNamespace(warning=lambda *args: None))
    crawler.engine = SimpleNamespace(downloader=SimpleNamespace(slots={'store.pk': SimpleNamespace(delay=1.5)}))
    instance = RetryAfterMiddleware.from_crawler(crawler)

    async def record(seconds: float) -> None:
        waits.append(seconds)

    instance.wait = record
    return instance


def test_429_waits_as_asked_then_gives_up() -> None:
    waits: list[float] = []
    instance = middleware(waits)
    request = Request('https://store.pk/products.json', meta={'download_slot': 'store.pk'})
    limited = Response(request.url, status=429, headers={'Retry-After': '45'}, request=request)

    retry = asyncio.run(instance.process_response(request, limited))
    assert isinstance(retry, Request) and retry.dont_filter
    assert retry.meta['rate_limit_retries'] == 1
    assert waits == [45]
    assert instance.crawler.engine.downloader.slots['store.pk'].delay == 5

    second = asyncio.run(instance.process_response(retry, limited.replace(request=retry)))
    final = asyncio.run(instance.process_response(second, limited.replace(request=second)))
    assert isinstance(final, Response) and final.status == 429
    assert waits == [45, 45]
    assert instance.crawler.stats.get_value('vextro/rate_limited/gave_up') == 1


def test_other_answers_pass_through_and_default_retry_skips_rate_limits() -> None:
    waits: list[float] = []
    instance = middleware(waits)
    request = Request('https://store.pk/products.json')
    ok = Response(request.url, status=200, request=request)
    assert asyncio.run(instance.process_response(request, ok)) is ok
    assert waits == []
    assert 429 not in project_settings.RETRY_HTTP_CODES
    assert 503 not in project_settings.RETRY_HTTP_CODES
    assert project_settings.DOWNLOADER_MIDDLEWARES['vextro_scraper.rate_limit.RetryAfterMiddleware'] > 550
