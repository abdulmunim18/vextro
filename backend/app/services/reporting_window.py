"""Reporting periods and price-history lookups shared by the dashboards."""

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status

from app.core.config import settings
from app.models.price_history import PriceHistory
from app.schemas.sme_dashboard import DashboardPeriod


DEFAULT_PERIOD_DAYS = 7
MAXIMUM_PERIOD_DAYS = 90


@dataclass(frozen=True)
class ReportingWindow:
    """A reporting period as exact moments. ``end`` is exclusive."""

    period: DashboardPeriod
    previous_start: datetime
    start: datetime
    end: datetime
    now: datetime

    def days(self) -> list[tuple[date, datetime]]:
        """Return each day of the period with the moment it ends."""

        return [
            (day, day_start(day + timedelta(days=1)))
            for day in (
                self.period.start_date + timedelta(days=offset)
                for offset in range(self.period.days)
            )
        ]


def day_start(day: date) -> datetime:
    """Return the moment a reporting day starts."""

    return datetime.combine(
        day,
        time.min,
        tzinfo=settings.digest_zoneinfo,
    )


def percentage_change(
    current: Decimal | int,
    previous: Decimal | int,
) -> Decimal | None:
    """Return a percentage change; a change from zero has none."""

    if not previous:
        return None

    return (
        (Decimal(current) - Decimal(previous))
        / Decimal(previous)
        * Decimal("100")
    ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def build_reporting_window(
    start_date: date | None,
    end_date: date | None,
) -> ReportingWindow:
    """Validate the requested dates and add the window before them."""

    now = datetime.now(timezone.utc)
    today = now.astimezone(settings.digest_zoneinfo).date()
    end_date = end_date or today
    start_date = start_date or (
        end_date - timedelta(days=DEFAULT_PERIOD_DAYS - 1)
    )
    days = (end_date - start_date).days + 1
    error: str | None = None

    if days < 1:
        error = "The start date cannot be later than the end date."
    elif end_date > today:
        error = "The end date cannot be in the future."
    elif days > MAXIMUM_PERIOD_DAYS:
        error = f"Select a range of {MAXIMUM_PERIOD_DAYS} days or less."

    if error is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=error,
        )

    previous_start = start_date - timedelta(days=days)

    return ReportingWindow(
        period=DashboardPeriod(
            start_date=start_date,
            end_date=end_date,
            previous_start_date=previous_start,
            previous_end_date=start_date - timedelta(days=1),
            days=days,
            is_current=end_date == today,
        ),
        previous_start=day_start(previous_start),
        start=day_start(start_date),
        end=day_start(end_date + timedelta(days=1)),
        now=now,
    )


def state_before(
    history: Sequence[PriceHistory],
    moment: datetime,
) -> PriceHistory | None:
    """Return the last recorded state before a moment."""

    index = bisect_left(
        history,
        moment,
        key=lambda point: point.captured_at,
    )

    return history[index - 1] if index else None


def price_changes(
    history: Sequence[PriceHistory],
    start: datetime,
    end: datetime,
) -> list[tuple[PriceHistory, PriceHistory]]:
    """Return (before, after) for each price change inside a window."""

    return [
        (before, after)
        for before, after in zip(history, history[1:])
        if start <= after.captured_at < end
        and before.currency == after.currency
        and before.price != after.price
    ]
