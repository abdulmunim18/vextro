"""Days that change shopping: Pakistan's calendar, used as demand features.

Islamic dates follow the moon, so they are approximate and can move by a day.
The flags are only candidates for the ``calendar`` method of
``demand_forecasting.engine``. With the current policy (margin 1) no product's
forecast uses them: they did not improve forecasts in
``demand_forecasting.benchmark``, which could only test UK dates.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Callable, Iterable

import numpy as np

# First and last fasting day.
RAMADAN = (
    (date(2022, 4, 3), date(2022, 5, 2)),
    (date(2023, 3, 23), date(2023, 4, 21)),
    (date(2024, 3, 12), date(2024, 4, 9)),
    (date(2025, 3, 2), date(2025, 3, 30)),
    (date(2026, 2, 19), date(2026, 3, 20)),
    (date(2027, 2, 8), date(2027, 3, 9)),
    (date(2028, 1, 28), date(2028, 2, 26)),
)
# First day of Eid-ul-Fitr and Eid-ul-Adha.
EIDS = (
    date(2022, 5, 3), date(2022, 7, 10),
    date(2023, 4, 22), date(2023, 6, 29),
    date(2024, 4, 10), date(2024, 6, 17),
    date(2025, 3, 31), date(2025, 6, 7),
    date(2026, 3, 21), date(2026, 5, 27),
    date(2027, 3, 10), date(2027, 5, 17),
    date(2028, 2, 27), date(2028, 5, 5),
)
# Fixed national holidays (month, day).
PAKISTAN_HOLIDAYS = ((2, 5), (3, 23), (5, 1), (8, 14), (11, 9), (12, 25))
EID_SHOPPING_DAYS = 10

EventCalendar = Callable[[Iterable[date]], "dict[str, np.ndarray]"]


def _within(days: list[date], spans: Iterable[tuple[date, date]]) -> np.ndarray:
    marked: set[date] = set()
    for start, end in spans:
        marked.update(start + timedelta(days=offset) for offset in range((end - start).days + 1))
    return np.array([day in marked for day in days], dtype=bool)


def pakistan_events(days: Iterable[date]) -> dict[str, np.ndarray]:
    """Ramadan, the days before and during each Eid, and national holidays."""

    days = list(days)
    return {
        "ramadan": _within(days, RAMADAN),
        "eid_shopping": _within(days, ((eid - timedelta(days=EID_SHOPPING_DAYS), eid + timedelta(days=2)) for eid in EIDS)),
        "national_holiday": np.array([(day.month, day.day) in PAKISTAN_HOLIDAYS for day in days], dtype=bool),
    }
