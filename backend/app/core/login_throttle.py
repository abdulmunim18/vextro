"""Slow down password guessing on the login endpoint.

Failed logins are counted per account (email) and per client address in a
sliding window. Once an account reaches its limit, every login for it is
refused until the oldest failure leaves the window, even with the right
password, so a guesser cannot keep trying. A successful login clears that
account's count. The address limit is higher, because several people can
share one address.

The counts live in this process. With several API workers each worker counts
on its own, and a restart clears them.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable


class LoginThrottle:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._by_account: dict[str, deque[float]] = defaultdict(deque)
        self._by_address: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    @staticmethod
    def _account_key(email: str) -> str:
        return email.strip().lower()

    def _prune(self, failures: deque[float], now: float, window: int) -> None:
        while failures and now - failures[0] >= window:
            failures.popleft()

    def retry_after(
        self,
        *,
        email: str,
        address: str | None,
        max_per_account: int,
        max_per_address: int,
        window_seconds: int,
    ) -> int | None:
        """Seconds to wait before this login may be tried, or None."""

        now = self._clock()
        waits: list[float] = []
        with self._lock:
            checks = [(self._by_account, self._account_key(email), max_per_account)]
            if address:
                checks.append((self._by_address, address, max_per_address))
            for table, key, limit in checks:
                if limit <= 0 or key not in table:
                    continue
                failures = table[key]
                self._prune(failures, now, window_seconds)
                if not failures:
                    del table[key]
                    continue
                if len(failures) >= limit:
                    # Wait until enough failures leave the window.
                    oldest_that_blocks = failures[len(failures) - limit]
                    waits.append(window_seconds - (now - oldest_that_blocks))
        if not waits:
            return None
        return max(int(max(waits)) + 1, 1)

    def record_failure(self, *, email: str, address: str | None) -> None:
        now = self._clock()
        with self._lock:
            self._by_account[self._account_key(email)].append(now)
            if address:
                self._by_address[address].append(now)

    def record_success(self, *, email: str) -> None:
        with self._lock:
            self._by_account.pop(self._account_key(email), None)

    def clear(self) -> None:
        with self._lock:
            self._by_account.clear()
            self._by_address.clear()


login_throttle = LoginThrottle()
