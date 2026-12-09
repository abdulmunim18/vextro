"""Turn captured prices into a regular daily series.

For forecasting, a day's price is the cheapest in-stock price seen that day.
A short gap (a missed scrape) is carried forward, because it does not mean the
price changed. A long gap breaks the series: only the latest unbroken stretch
is modelled, so a model never "bridges" weeks it never saw.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from math import isfinite

import numpy as np

MAX_FILL_DAYS = 3


@dataclass(frozen=True)
class DailySeries:
    """One value per calendar day, oldest first."""

    dates: tuple[date, ...]
    values: np.ndarray
    observed_days: int
    filled_days: int
    non_scraped_days: int = 0

    def __len__(self) -> int:
        return len(self.dates)

    @property
    def start_date(self) -> date:
        return self.dates[0]

    @property
    def end_date(self) -> date:
        return self.dates[-1]

    @property
    def last_price(self) -> float:
        return float(self.values[-1])


def build_daily_series(
    observations: Iterable[tuple[date | datetime, float] | tuple[date | datetime, float, str]],
    *,
    max_fill_days: int = MAX_FILL_DAYS,
    keep_latest_stretch: bool = True,
) -> DailySeries | None:
    """Build a series from ``(day, price[, source])`` rows.

    With ``keep_latest_stretch=False`` every gap is carried forward, which the
    caller must then disclose.
    """

    cheapest: dict[date, float] = {}
    non_scraped: set[date] = set()
    for row in observations:
        day, price = row[0], float(row[1])
        if isinstance(day, datetime):
            day = day.date()
        if not isfinite(price) or price <= 0:
            continue
        if len(row) > 2 and row[2] not in (None, "scraper"):
            non_scraped.add(day)
        cheapest[day] = min(price, cheapest.get(day, price))
    if not cheapest:
        return None

    days = sorted(cheapest)
    start = days[0]
    if keep_latest_stretch:
        for previous, current in zip(days, days[1:]):
            if (current - previous).days - 1 > max_fill_days:
                start = current

    dates: list[date] = []
    values: list[float] = []
    day = start
    last = cheapest[start]
    observed = 0
    while day <= days[-1]:
        if day in cheapest:
            last = cheapest[day]
            observed += 1
        dates.append(day)
        values.append(last)
        day += timedelta(days=1)
    return DailySeries(
        dates=tuple(dates),
        values=np.asarray(values, dtype=float),
        observed_days=observed,
        filled_days=len(dates) - observed,
        non_scraped_days=len(non_scraped & set(dates)),
    )
