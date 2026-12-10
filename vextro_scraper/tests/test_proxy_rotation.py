import asyncio
import importlib

import pytest
from scrapy.exceptions import IgnoreRequest, NotConfigured
from scrapy.http import HtmlResponse, Request, Response, TextResponse
from scrapy.utils.test import get_crawler
from twisted.internet.error import TCPTimedOutError

from vextro_scraper import settings as project_settings
from vextro_scraper.proxy_pool import ProxyConfigError, ProxyPool, mask_proxy_url, parse_proxy_list
from vextro_scraper.proxy_rotation import ProxyRotationMiddleware, store_of

LIST = 'http://u:secret@10.0.0.1:8000, http://10.0.0.2:8000\nhttp://10.0.0.3:8000'


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def make_pool(urls=('http://10.0.0.1:1', 'http://10.0.0.2:1', 'http://10.0.0.3:1'), **kwargs):
    clock = Clock()
    return ProxyPool(list(urls), clock=clock, **kwargs), clock


def make_middleware(**settings):
    values = {'PROXY_ENABLED': True, 'PROXY_LIST': LIST, 'PROXY_MAX_ATTEMPTS': 3, **settings}
    crawler = get_crawler(settings_dict=values)
    crawler.stats.open_spider()
    instance = ProxyRotationMiddleware.from_crawler(crawler)
    clock = Clock()
    instance.pool.clock = clock
    waits = []

    async def record(seconds):
        waits.append(seconds)
        clock.now += seconds

    instance.wait = record
    return instance, clock, waits


def send(instance, request):
    asyncio.run(instance.process_request(request))
    return request


# 1. Reading the list


def test_list_parsing_comments_defaults_and_masking():
    text = '# team proxies\nhttp://u:secret@10.0.0.1:8000,10.0.0.2:3128  # no scheme\n\nhttp://10.0.0.2:3128\n'
    assert parse_proxy_list(text) == ['http://u:secret@10.0.0.1:8000', 'http://10.0.0.2:3128']
    assert mask_proxy_url('http://u:secret@10.0.0.1:8000') == 'http://u:***@10.0.0.1:8000'
    assert mask_proxy_url(None) == 'direct'
    with pytest.raises(ProxyConfigError, match='socks'):
        parse_proxy_list('socks5://10.0.0.1:1080')
    with pytest.raises(ProxyConfigError, match='port'):
        parse_proxy_list('http://10.0.0.1')


def test_stats_never_contain_the_password():
    pool = ProxyPool(parse_proxy_list(LIST))
    assert 'secret' not in repr(pool.stats())


def test_empty_list_with_rotation_on_is_an_error_and_file_is_read(tmp_path):
    with pytest.raises(ProxyConfigError):
        ProxyPool([])
    file = tmp_path / 'proxies.txt'
    file.write_text('http://10.0.0.9:80\n# off\n', encoding='utf-8')
    crawler = get_crawler(settings_dict={'PROXY_LIST_FILE': str(file), 'PROXY_INCLUDE_DIRECT': True})
    pool = ProxyPool.from_settings(crawler.settings)
    assert [p.id for p in pool.proxies] == ['p1', 'direct']
    assert pool.proxies[1].url is None


# 2. Order


def test_round_robin_skips_resting_proxies_and_keeps_order():
    pool, _ = make_pool()
    assert [pool.next('a.pk').id for _ in range(4)] == ['p1', 'p2', 'p3', 'p1']
    pool.mark_failure(pool.proxies[1])
    assert [pool.next('a.pk').id for _ in range(3)] == ['p3', 'p1', 'p3']


def test_least_used_and_random_strategies():
    pool, _ = make_pool(strategy='least_used')
    pool.proxies[0].requests = 5
    pool.proxies[1].requests = 1
    pool.proxies[2].requests = 3
    assert pool.next('a.pk').id == 'p2'
    pool, _ = make_pool(strategy='random')
    assert {pool.next('a.pk').id for _ in range(60)} == {'p1', 'p2', 'p3'}
    with pytest.raises(ProxyConfigError):
        make_pool(strategy='fastest')


# 3, 4, 5. Failures, 407 and blocks


def test_failure_rest_doubles_then_recovers_and_success_resets_it():
    pool, clock = make_pool(urls=['http://10.0.0.1:1'], cooldown_base=10, cooldown_max=25)
    proxy = pool.proxies[0]
    assert pool.mark_failure(proxy) == 10
    assert pool.next('a.pk') is None
    assert pool.seconds_until_free('a.pk') == 10
    assert pool.mark_failure(proxy) == 20
    assert pool.mark_failure(proxy) == 25
    clock.now += 25
    assert pool.next('a.pk') is proxy
    pool.mark_success(proxy, 120)
    assert pool.mark_failure(proxy) == 10


def test_block_rests_the_proxy_for_that_store_only():
    pool, clock = make_pool(urls=['http://10.0.0.1:1'])
    proxy = pool.proxies[0]
    pool.mark_blocked(proxy, 'daraz.pk', 90)
    assert pool.next('daraz.pk') is None
    assert pool.next('priceoye.pk') is proxy
    assert pool.stats()[0]['blocked_stores'] == ['daraz.pk']
    clock.now += 90
    assert pool.next('daraz.pk') is proxy


def test_407_disables_the_proxy_and_resends():
    instance, _, _ = make_middleware()
    request = send(instance, Request('https://www.daraz.pk/phones/'))
    assert request.meta['vextro_proxy_id'] == 'p1'
    retry = instance.process_response(request, Response(request.url, status=407, request=request))
    assert isinstance(retry, Request)
    assert instance.pool.get('p1').disabled
    send(instance, retry)
    assert retry.meta['vextro_proxy_id'] != 'p1'


# 6. Rotation in the middleware


def test_request_gets_proxy_user_agent_and_own_slot():
    instance, _, _ = make_middleware()
    first = send(instance, Request('https://www.daraz.pk/phones/'))
    second = send(instance, Request('https://www.daraz.pk/phones/?page=2'))
    assert first.meta['proxy'] == 'http://u:secret@10.0.0.1:8000'
    assert second.meta['proxy'] == 'http://10.0.0.2:8000'
    assert first.meta['download_slot'] == 'daraz.pk|p1'
    assert second.meta['download_slot'] == 'daraz.pk|p2'
    assert first.headers['User-Agent'] != second.headers['User-Agent']
    # A proxy keeps its browser for the whole run (p3 is used, then p1 again).
    for _ in range(1):
        send(instance, Request('https://priceoye.pk/'))
    again = send(instance, Request('https://priceoye.pk/x'))
    assert again.meta['vextro_proxy_id'] == 'p1'
    assert again.headers['User-Agent'] == first.headers['User-Agent']


def test_blocked_answer_is_resent_through_another_proxy_until_attempts_run_out():
    instance, _, _ = make_middleware()
    request = send(instance, Request('https://www.daraz.pk/phones/', meta={'page': 1}))
    blocked = Response(request.url, status=429, headers={'Retry-After': '120'}, request=request)

    retry = instance.process_response(request, blocked)
    assert isinstance(retry, Request) and retry.dont_filter
    assert retry.meta == {'page': 1, 'proxy_attempts': 1, 'download_timeout': 40}
    assert instance.pool.get('p1').blocked_until['daraz.pk'] == instance.pool.clock() + 120

    send(instance, retry)
    assert retry.meta['vextro_proxy_id'] == 'p2'
    third = instance.process_response(retry, blocked.replace(request=retry))
    send(instance, third)
    assert third.meta['vextro_proxy_id'] == 'p3'
    final = instance.process_response(third, blocked.replace(request=third))
    # Out of attempts: the answer goes on to RetryAfterMiddleware and the spider.
    assert isinstance(final, Response) and final.status == 429
    assert instance.crawler.stats.get_value('vextro/proxy/gave_up') == 1


def test_anti_bot_page_with_status_200_counts_as_a_block():
    instance, _, _ = make_middleware()
    request = send(instance, Request('https://www.daraz.pk/phones/'))
    challenge = HtmlResponse(
        'https://www.daraz.pk/_____tmd_____/punish?x5secdata=1',
        status=200,
        body=b'<html><body>slide to verify</body></html>',
        request=request,
    )
    assert isinstance(instance.process_response(request, challenge), Request)

    request = send(instance, Request('https://www.daraz.pk/phones/'))
    page = HtmlResponse(request.url, body=b'<html><body>Phones</body></html>', request=request)
    assert instance.process_response(request, page) is page

    request = send(instance, Request('https://my.daraz.pk/pdp/review/getReviewList'))
    json_page = TextResponse(request.url, body=b'{"model": "punish later"}', request=request)
    assert instance.process_response(request, json_page) is json_page


def test_proxy_error_rests_the_proxy_and_moves_on():
    instance, _, _ = make_middleware()
    request = send(instance, Request('https://priceoye.pk/mobiles'))
    retry = instance.process_exception(request, TCPTimedOutError())
    assert isinstance(retry, Request)
    assert instance.pool.get('p1').failures == 1
    send(instance, retry)
    assert retry.meta['vextro_proxy_id'] == 'p2'
    # A request dropped on purpose is not the proxy's fault.
    other = send(instance, Request('https://priceoye.pk/x'))
    assert instance.process_exception(other, IgnoreRequest('robots')) is None


# 7. Every proxy blocked


def test_all_blocked_waits_for_the_first_free_proxy_then_gives_up_past_max_wait():
    instance, _, waits = make_middleware(PROXY_MAX_WAIT=100)
    for proxy in instance.pool.proxies:
        instance.pool.mark_blocked(proxy, 'daraz.pk', 60)
    request = send(instance, Request('https://www.daraz.pk/phones/'))
    assert waits == [60]
    assert request.meta['vextro_proxy_id']

    for proxy in instance.pool.proxies:
        instance.pool.mark_blocked(proxy, 'daraz.pk', 500)
    with pytest.raises(IgnoreRequest, match='all_proxies_blocked'):
        send(instance, Request('https://www.daraz.pk/phones/'))
    # Other stores are unaffected.
    assert send(instance, Request('https://priceoye.pk/')).meta['proxy']


def test_request_can_opt_out_of_rotation():
    instance, _, _ = make_middleware()
    request = send(instance, Request('https://priceoye.pk/', meta={'dont_rotate_proxy': True}))
    assert 'proxy' not in request.meta


# 10, 11. Off switch and environment


def test_rotation_is_off_by_default_and_registered_before_http_proxy():
    with pytest.raises(NotConfigured):
        ProxyRotationMiddleware.from_crawler(get_crawler(settings_dict={'PROXY_ENABLED': False}))
    priority = project_settings.DOWNLOADER_MIDDLEWARES['vextro_scraper.proxy_rotation.ProxyRotationMiddleware']
    assert project_settings.DOWNLOADER_MIDDLEWARES['vextro_scraper.rate_limit.RetryAfterMiddleware'] < priority < 750


def test_settings_read_the_environment(monkeypatch):
    for name in ('PROXY_ENABLED', 'ROBOTSTXT_OBEY', 'PROXY_LIST'):
        monkeypatch.delenv(name, raising=False)
    defaults = importlib.reload(project_settings)
    assert defaults.PROXY_ENABLED is False
    assert defaults.ROBOTSTXT_OBEY is False

    monkeypatch.setenv('PROXY_ENABLED', 'true')
    monkeypatch.setenv('ROBOTSTXT_OBEY', 'true')
    monkeypatch.setenv('PROXY_LIST', 'http://10.0.0.1:80')
    changed = importlib.reload(project_settings)
    assert changed.PROXY_ENABLED is True
    assert changed.ROBOTSTXT_OBEY is True
    assert changed.PROXY_LIST == 'http://10.0.0.1:80'

    for name in ('PROXY_ENABLED', 'ROBOTSTXT_OBEY', 'PROXY_LIST'):
        monkeypatch.delenv(name)
    importlib.reload(project_settings)


def test_store_of_ignores_www_and_case():
    assert store_of('https://WWW.Daraz.pk/phones/') == 'daraz.pk'
    assert store_of('https://my.daraz.pk/pdp') == 'my.daraz.pk'


# Fixes after the first real crawl (10 Dec 2026)


def test_repeated_blocks_double_the_rest_and_success_resets_it():
    pool, clock = make_pool(urls=['http://10.0.0.1:1'], cooldown_base=30, cooldown_max=100)
    proxy = pool.proxies[0]
    assert [pool.mark_blocked(proxy, 'priceoye.pk') for _ in range(3)] == [30, 60, 100]
    # A longer Retry-After still wins; the streak is per store.
    assert pool.mark_blocked(proxy, 'daraz.pk', 90) == 90
    pool.mark_success(proxy, 10, 'priceoye.pk')
    assert pool.mark_blocked(proxy, 'priceoye.pk') == 30
    assert pool.mark_blocked(proxy, 'daraz.pk') == 60


def test_requests_through_a_proxy_get_a_shorter_timeout():
    instance, _, _ = make_middleware(PROXY_DOWNLOAD_TIMEOUT=40)
    assert send(instance, Request('https://priceoye.pk/', meta={'download_timeout': 180})).meta['download_timeout'] == 40
    assert send(instance, Request('https://priceoye.pk/a', meta={'download_timeout': 15})).meta['download_timeout'] == 15
    assert send(instance, Request('https://priceoye.pk/b')).meta['download_timeout'] == 40
