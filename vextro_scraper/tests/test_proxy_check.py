import requests
from scrapy.settings import Settings

from vextro_scraper import proxy_check, scheduler
from vextro_scraper.proxy_pool import parse_proxy_list


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=''):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError('not json')
        return self._payload


def fake_get(answers):
    calls = []

    def get(url, proxies=None, headers=None, timeout=None):
        key = proxies['https'] if proxies else 'direct'
        calls.append((url, key, headers, timeout))
        answer = answers[key]
        if isinstance(answer, Exception):
            raise answer
        return answer

    get.calls = calls
    return get


def settings(**values):
    result = Settings()
    result.setdict({'PROXY_CHECK_URL': 'https://ip.test/json', 'PROXY_CHECK_TIMEOUT': 7, **values})
    return result


def test_provider_export_format_is_read():
    assert parse_proxy_list('9.9.9.9:6540:user1:pa:ss\n8.8.8.8:80') == [
        'http://user1:pa:ss@9.9.9.9:6540',
        'http://8.8.8.8:80',
    ]


def test_each_proxy_is_checked_and_reported_without_password():
    get = fake_get(
        {
            'http://u:secret@10.0.0.1:80': FakeResponse(payload={'ip': '203.0.113.1'}),
            'http://10.0.0.2:80': requests.ConnectTimeout(),
            'http://10.0.0.3:80': FakeResponse(status_code=407),
            'direct': FakeResponse(text='198.51.100.7\n'),
        }
    )
    rows = proxy_check.check_pool(
        settings(
            PROXY_LIST='http://u:secret@10.0.0.1:80,http://10.0.0.2:80,http://10.0.0.3:80',
            PROXY_INCLUDE_DIRECT=True,
        ),
        get,
    )
    assert [(r['id'], r['ok'], r['exit_ip'], r['error']) for r in rows] == [
        ('p1', True, '203.0.113.1', ''),
        ('p2', False, '', 'ConnectTimeout'),
        ('p3', False, '', 'HTTP 407'),
        ('direct', True, '198.51.100.7', ''),
    ]
    assert get.calls[0][0] == 'https://ip.test/json' and get.calls[0][3] == 7
    assert get.calls[0][2]['User-Agent'] != get.calls[3][2]['User-Agent']

    table = proxy_check.format_table(rows)
    assert 'secret' not in table and 'http://u:***@10.0.0.1:80' in table
    assert 'FAIL ConnectTimeout' in table
    assert table.splitlines()[-1] == '2 of 4 working, 2 different exit IP(s).'


def test_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(proxy_check, 'project_settings', lambda: settings(PROXY_LIST='http://10.0.0.1:80'))
    ok = fake_get({'http://10.0.0.1:80': FakeResponse(payload={'ip': '203.0.113.1'})})
    assert proxy_check.main([], ok) == 0
    assert 'PROXY_ENABLED is false' in capsys.readouterr().out

    down = fake_get({'http://10.0.0.1:80': requests.ConnectionError()})
    assert proxy_check.main([], down) == 1

    monkeypatch.setattr(proxy_check, 'project_settings', lambda: settings(PROXY_LIST='socks5://10.0.0.1:1080'))
    assert proxy_check.main([], ok) == 2
    assert 'socks' in capsys.readouterr().out


def test_scheduler_logs_the_check_only_when_rotation_is_on(monkeypatch):
    lines = []
    monkeypatch.setattr(scheduler, '_log', lines.append)
    monkeypatch.setattr(
        proxy_check,
        'check_pool',
        lambda _settings: [{'id': 'p1', 'proxy': 'http://10.0.0.1:80', 'ok': False, 'exit_ip': '', 'latency_ms': None, 'error': 'ConnectTimeout'}],
    )
    monkeypatch.delenv('PROXY_ENABLED', raising=False)
    scheduler._check_proxies()
    assert lines == []

    monkeypatch.setenv('PROXY_ENABLED', 'true')
    scheduler._check_proxies()
    assert any('FAIL ConnectTimeout' in line for line in lines)
    assert lines[-1] == 'No proxy works; store requests will fail until one does.'
