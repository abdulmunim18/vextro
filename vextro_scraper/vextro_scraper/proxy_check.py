"""Check every proxy in the pool and show the address the stores will see.

    python -m vextro_scraper.proxy_check

Reads the same PROXY_* settings as the crawl, requests ``PROXY_CHECK_URL``
(an IP echo service) once through each proxy and prints one row per proxy:
id, masked URL, OK/FAIL, exit IP and latency. Exit code 0 when at least one
proxy works, 1 when none does, 2 when the list itself is wrong.

The scheduler runs the same check when it starts, so its log shows which
proxies were usable for that crawl.
"""

from __future__ import annotations

import sys
import time

import requests
from scrapy.settings import Settings

from vextro_scraper.proxy_pool import Proxy, ProxyConfigError, ProxyPool

DEFAULT_CHECK_URL = 'https://api.ipify.org?format=json'


def project_settings() -> Settings:
    settings = Settings()
    settings.setmodule('vextro_scraper.settings', priority='project')
    return settings


def exit_ip(response: requests.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        return response.text.strip()[:45]
    if isinstance(data, dict):
        return str(data.get('ip') or data.get('origin') or '?')
    return '?'


def check_proxy(proxy: Proxy, url: str, timeout: float, get=requests.get) -> dict:
    proxies = {'http': proxy.url, 'https': proxy.url} if proxy.url else None
    headers = {'User-Agent': proxy.user_agent} if proxy.user_agent else None
    started = time.monotonic()
    row = {'id': proxy.id, 'proxy': proxy.masked_url, 'ok': False, 'exit_ip': '', 'latency_ms': None, 'error': ''}
    try:
        response = get(url, proxies=proxies, headers=headers, timeout=timeout)
    except requests.RequestException as error:
        row['error'] = type(error).__name__
        return row
    row['latency_ms'] = round((time.monotonic() - started) * 1000)
    if response.status_code != 200:
        row['error'] = f'HTTP {response.status_code}'
        return row
    row.update(ok=True, exit_ip=exit_ip(response))
    return row


def check_pool(settings: Settings, get=requests.get) -> list[dict]:
    pool = ProxyPool.from_settings(settings)
    url = settings.get('PROXY_CHECK_URL') or DEFAULT_CHECK_URL
    timeout = settings.getfloat('PROXY_CHECK_TIMEOUT', 15)
    return [check_proxy(proxy, url, timeout, get) for proxy in pool.proxies]


def format_table(rows: list[dict]) -> str:
    header = ('ID', 'PROXY', 'RESULT', 'EXIT IP', 'MS')
    lines = [
        (
            row['id'],
            row['proxy'],
            'OK' if row['ok'] else f"FAIL {row['error']}",
            row['exit_ip'] or '-',
            '-' if row['latency_ms'] is None else str(row['latency_ms']),
        )
        for row in rows
    ]
    widths = [max(len(str(cell)) for cell in column) for column in zip(header, *lines)]
    out = ['  '.join(str(cell).ljust(width) for cell, width in zip(line, widths)) for line in (header, *lines)]
    working = [row for row in rows if row['ok']]
    out.append(
        f'{len(working)} of {len(rows)} working, '
        f'{len({row["exit_ip"] for row in working})} different exit IP(s).'
    )
    return '\n'.join(out)


def main(argv: list[str] | None = None, get=requests.get) -> int:
    settings = project_settings()
    try:
        rows = check_pool(settings, get)
    except ProxyConfigError as error:
        print(f'Proxy list problem: {error}')
        return 2
    if not settings.getbool('PROXY_ENABLED'):
        print('Note: PROXY_ENABLED is false, so the crawl does not use these proxies yet.')
    print(format_table(rows))
    return 0 if any(row['ok'] for row in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
