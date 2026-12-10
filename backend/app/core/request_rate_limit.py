"""Limit how often one client address may call a public endpoint.

Requests are counted per key (the client address) in a sliding 60-second
window. Like the login throttle, the counts live in this process: with
several API workers each worker counts on its own, and a restart clears them.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

WINDOW_SECONDS = 60
# Forget idle addresses once this many are held, so the table cannot grow
# without bound.
MAX_TRACKED_KEYS = 10_000


class RequestRateLimit:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._requests: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, requests: deque[float], now: float) -> None:
        while requests and now - requests[0] >= WINDOW_SECONDS:
            requests.popleft()

    def hit(self, key: str, limit: int) -> int | None:
        """Count one request for ``key``.

        Returns the seconds to wait when ``key`` already made ``limit``
        requests in the window (the request is then not counted), else
        None. A limit of 0 or less switches the check off.
        """

        if limit <= 0:
            return None
        now = self._clock()
        with self._lock:
            if len(self._requests) >= MAX_TRACKED_KEYS and key not in self._requests:
                for other in list(self._requests):
                    self._prune(self._requests[other], now)
                    if not self._requests[other]:
                        del self._requests[other]
            requests = self._requests[key]
            self._prune(requests, now)
            if len(requests) >= limit:
                return max(int(WINDOW_SECONDS - (now - requests[0])) + 1, 1)
            requests.append(now)
        return None

    def clear(self) -> None:
        with self._lock:
            self._requests.clear()


# POST /api/v1/products/{id}/refresh, which anyone may call.
product_refresh_rate_limit = RequestRateLimit()
