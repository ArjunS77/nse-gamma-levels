"""Repeats a job on a fixed interval while the market is open."""

from __future__ import annotations

import time
from datetime import datetime, timedelta

from .clock import IST, MarketCalendar, now_ist


def next_tick(moment: datetime, calendar: MarketCalendar, minutes: float) -> datetime:
    """The next multiple of the interval, counted from the market open."""
    start = datetime.combine(moment.date(), calendar.open, IST)
    if moment < start:
        return start
    interval = timedelta(minutes=minutes)
    return start + interval * ((moment - start) // interval + 1)


def run_loop(
    job, calendar: MarketCalendar, minutes: float, max_runs: int | None = None,
    ignore_hours: bool = False, now=now_ist, sleep=time.sleep, say=print,
) -> int:  # fmt: skip
    """Call job() now if the market is open, then at every tick until it closes.

    Started before the open on a trading day, it waits. Returns the number of runs.
    """
    runs = 0
    while max_runs is None or runs < max_runs:
        moment = now()
        if not ignore_hours and not calendar.is_open(moment):
            opens_today = calendar.is_trading_day(moment.date()) and moment.time() < calendar.open
            if not opens_today:
                say(f"Market is closed ({moment:%a %d-%b-%Y %H:%M} IST). Loop finished after {runs} runs.")
                return runs
            say(f"Waiting for the market to open at {calendar.open:%H:%M} IST.")
        else:
            job()
            runs += 1
            if runs == max_runs:
                break
            moment = now()
        if ignore_hours:
            sleep(minutes * 60)
        else:
            sleep((next_tick(moment, calendar, minutes) - moment).total_seconds())
    return runs
