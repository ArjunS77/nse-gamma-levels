"""Indian market time: IST, trading days, expiry times."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
EXPIRY_TIME = time(15, 30)
YEAR_SECONDS = 365 * 24 * 3600


def now_ist() -> datetime:
    return datetime.now(IST)


def expiry_datetime(expiry: date) -> datetime:
    return datetime.combine(expiry, EXPIRY_TIME, IST)


def years_to_expiry(expiry: date, asof: datetime, min_minutes: float = 0) -> float:
    """Calendar time to 15:30 IST on expiry day, in years, never below the floor."""
    seconds = (expiry_datetime(expiry) - asof).total_seconds()
    return max(seconds, min_minutes * 60) / YEAR_SECONDS


def parse_expiry(text: str) -> date:
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Could not read the date '{text}'. Use a form like 29-Dec-2026.")


@dataclass
class MarketCalendar:
    open: time
    close: time
    holidays: set[date] = field(default_factory=set)

    def is_trading_day(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self.holidays

    def is_open(self, moment: datetime) -> bool:
        return self.is_trading_day(moment.date()) and self.open <= moment.time() < self.close

    def last_market_moment(self, moment: datetime) -> datetime:
        """The moment itself if the market is open, otherwise the previous close."""
        if self.is_open(moment):
            return moment
        day = moment.date()
        if not (self.is_trading_day(day) and moment.time() >= self.close):
            day -= timedelta(days=1)
            while not self.is_trading_day(day):
                day -= timedelta(days=1)
        return datetime.combine(day, self.close, IST)
