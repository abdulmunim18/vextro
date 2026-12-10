"""A pool of outgoing proxies that the crawl rotates through.

Every request leaves through the next proxy in the pool. A proxy that fails
(timeout, refused connection) is rested for a while that doubles on each
failure in a row. A proxy that a store blocks (403/429/503 or the store's
anti-bot page) is rested for that store only, so it keeps serving the other
stores. A proxy whose credentials are refused (407) is not used again in the
run.

The pool never hands out credentials: ``stats()`` and log lines use the
masked URL.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

SUPPORTED_SCHEMES = ('http', 'https')
STRATEGIES = ('round_robin', 'random', 'least_used')

# Current desktop and mobile browsers. Each proxy keeps one of them for the
# whole run, so a store sees one consistent browser per IP address.
USER_AGENTS = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Linux; Android 14; SM-S921B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
    'Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
)


class ProxyConfigError(ValueError):
    """The proxy list cannot be used as written."""


def mask_proxy_url(url: str | None) -> str:
    """Return the URL with its password replaced, safe for logs and the API."""

    if not url:
        return 'direct'
    parts = urlsplit(url)
    if parts.password is None:
        return url
    host = parts.hostname or ''
    if parts.port:
        host = f'{host}:{parts.port}'
    return urlunsplit((parts.scheme, f'{parts.username}:***@{host}', parts.path, '', ''))


def parse_proxy_list(text: str) -> list[str]:
    """Read proxy URLs separated by commas or new lines; ``#`` starts a comment."""

    urls: list[str] = []
    for line in (text or '').splitlines():
        line = line.split('#', 1)[0]
        for entry in line.split(','):
            url = entry.strip()
            if not url:
                continue
            fields = url.split(':', 3)
            if '://' not in url and '@' not in url and len(fields) == 4:
                # host:port:user:pass, as providers such as Webshare export it.
                host, port, user, password = fields
                url = f'http://{user}:{password}@{host}:{port}'
            if '://' not in url:
                url = f'http://{url}'
            parts = urlsplit(url)
            if parts.scheme.lower() not in SUPPORTED_SCHEMES:
                raise ProxyConfigError(
                    f'{mask_proxy_url(url)}: only http:// and https:// proxies '
                    'are supported (socks needs an extra package).'
                )
            if not parts.hostname or not parts.port:
                raise ProxyConfigError(f'{mask_proxy_url(url)}: give host and port, e.g. http://1.2.3.4:8080')
            if url not in urls:
                urls.append(url)
    return urls


@dataclass
class Proxy:
    id: str
    url: str | None  # None is the machine's own connection
    user_agent: str
    requests: int = 0
    successes: int = 0
    failures: int = 0
    blocks: int = 0
    latency_total_ms: float = 0.0
    disabled: bool = False
    failure_streak: int = 0
    resting_until: float = 0.0
    blocked_until: dict[str, float] = field(default_factory=dict)
    block_streak: dict[str, int] = field(default_factory=dict)

    @property
    def masked_url(self) -> str:
        return mask_proxy_url(self.url)

    def free_at(self, store: str) -> float:
        """Monotonic time from which this proxy may serve ``store``."""

        return max(self.resting_until, self.blocked_until.get(store, 0.0))


class ProxyPool:
    def __init__(
        self,
        urls: list[str],
        *,
        include_direct: bool = False,
        strategy: str = 'round_robin',
        cooldown_base: float = 30,
        cooldown_max: float = 600,
        rotate_user_agents: bool = True,
        clock=time.monotonic,
        rng: random.Random | None = None,
    ):
        if strategy not in STRATEGIES:
            raise ProxyConfigError(f'PROXY_STRATEGY must be one of {", ".join(STRATEGIES)}')
        members: list[str | None] = list(urls)
        if include_direct:
            members.append(None)
        if not members:
            raise ProxyConfigError('Proxy rotation is on but PROXY_LIST and PROXY_LIST_FILE are empty.')
        self.proxies = [
            Proxy(
                id='direct' if url is None else f'p{index}',
                url=url,
                user_agent=USER_AGENTS[(index - 1) % len(USER_AGENTS)] if rotate_user_agents else '',
            )
            for index, url in enumerate(members, start=1)
        ]
        self.strategy = strategy
        self.cooldown_base = cooldown_base
        self.cooldown_max = cooldown_max
        self.clock = clock
        self.rng = rng or random.Random()
        self._cursor = 0

    @classmethod
    def from_settings(cls, settings, **kwargs) -> 'ProxyPool':
        text = settings.get('PROXY_LIST') or ''
        list_file = settings.get('PROXY_LIST_FILE')
        if list_file:
            path = Path(list_file)
            if not path.is_file():
                raise ProxyConfigError(f'PROXY_LIST_FILE {path} does not exist.')
            text = f'{text}\n{path.read_text(encoding="utf-8")}'
        return cls(
            parse_proxy_list(text),
            include_direct=settings.getbool('PROXY_INCLUDE_DIRECT', False),
            strategy=(settings.get('PROXY_STRATEGY') or 'round_robin').strip().lower(),
            cooldown_base=settings.getfloat('PROXY_COOLDOWN_BASE', 30),
            cooldown_max=settings.getfloat('PROXY_COOLDOWN_MAX', 600),
            rotate_user_agents=settings.getbool('USER_AGENT_ROTATION', True),
            **kwargs,
        )

    def next(self, store: str) -> Proxy | None:
        """The proxy for the next request to ``store``, or None if all are resting."""

        now = self.clock()
        free = [p for p in self.proxies if not p.disabled and p.free_at(store) <= now]
        if not free:
            return None
        if self.strategy == 'random':
            chosen = self.rng.choice(free)
        elif self.strategy == 'least_used':
            chosen = min(free, key=lambda p: p.requests)
        else:
            # Walk the full list from the cursor so the order stays fixed
            # while resting proxies are skipped.
            count = len(self.proxies)
            for step in range(count):
                candidate = self.proxies[(self._cursor + step) % count]
                if candidate in free:
                    self._cursor = (self._cursor + step + 1) % count
                    chosen = candidate
                    break
        chosen.requests += 1
        return chosen

    def seconds_until_free(self, store: str) -> float | None:
        """How long until some proxy can serve ``store``; None if all are disabled."""

        times = [p.free_at(store) for p in self.proxies if not p.disabled]
        if not times:
            return None
        return max(min(times) - self.clock(), 0.0)

    def get(self, proxy_id: str | None) -> Proxy | None:
        return next((p for p in self.proxies if p.id == proxy_id), None)

    def mark_success(self, proxy: Proxy, latency_ms: float = 0.0, store: str | None = None) -> None:
        proxy.successes += 1
        proxy.failure_streak = 0
        if store:
            proxy.block_streak.pop(store, None)
        proxy.latency_total_ms += max(latency_ms, 0.0)

    def mark_failure(self, proxy: Proxy) -> float:
        """The proxy itself failed; rest it everywhere. Returns the rest in seconds."""

        proxy.failures += 1
        proxy.failure_streak += 1
        rest = min(self.cooldown_base * 2 ** (proxy.failure_streak - 1), self.cooldown_max)
        proxy.resting_until = self.clock() + rest
        return rest

    def mark_blocked(self, proxy: Proxy, store: str, seconds: float | None = None) -> float:
        """The store refused this proxy; rest it for that store only.

        Each block in a row doubles the rest, so an address a store has
        banned is soon tried only every few minutes. Retry-After, when the
        store sends a longer one, wins.
        """

        proxy.blocks += 1
        streak = proxy.block_streak.get(store, 0) + 1
        proxy.block_streak[store] = streak
        rest = min(max(seconds or 0.0, self.cooldown_base * 2 ** (streak - 1)), self.cooldown_max)
        proxy.blocked_until[store] = self.clock() + rest
        return rest

    def disable(self, proxy: Proxy) -> None:
        proxy.disabled = True

    def stats(self) -> list[dict]:
        """Per-proxy numbers for monitoring. Never contains a password."""

        now = self.clock()
        rows = []
        for p in self.proxies:
            if p.disabled:
                state = 'disabled'
            elif p.resting_until > now:
                state = 'resting'
            else:
                state = 'healthy'
            rows.append(
                {
                    'id': p.id,
                    'proxy': p.masked_url,
                    'state': state,
                    'requests': p.requests,
                    'successes': p.successes,
                    'failures': p.failures,
                    'blocks': p.blocks,
                    'avg_latency_ms': round(p.latency_total_ms / p.successes) if p.successes else None,
                    'blocked_stores': sorted(s for s, until in p.blocked_until.items() if until > now),
                }
            )
        return rows
