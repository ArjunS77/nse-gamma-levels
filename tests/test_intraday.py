"""Expected move, the neutral zone and the split by expiry."""

from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from gex import blackscholes as bs
from gex import intraday
from gex.chain import LEG_COLUMNS, ChainSnapshot
from gex.clock import IST, MarketCalendar, years_to_expiry
from gex.levels import analyse

WEEKLY, MONTHLY = date(2026, 12, 22), date(2026, 12, 29)
CLOSE = datetime(2026, 12, 21, 15, 30, tzinfo=IST)  # a Monday
SPOT, RATE, VOL = 25000.0, 0.065, 0.12


@pytest.fixture
def calendar(config):
    return MarketCalendar(config.market_open, config.market_close, {date(2026, 12, 25)})


def legs(config, asof=CLOSE, expiries=(WEEKLY, MONTHLY), calls=1000.0, puts=900.0, spot=SPOT):
    """A chain priced at one volatility, with more calls than puts above spot and the reverse below."""
    rows = []
    for expiry in expiries:
        years = years_to_expiry(expiry, asof, config.min_minutes_to_expiry)
        for strike in np.arange(24000.0, 26001.0, 100):
            for side, sign, oi in (("CE", 1, calls if strike >= SPOT else 200), ("PE", -1, puts if strike <= SPOT else 200)):
                rows.append((expiry, strike, side, oi, 0.0, 1.0, float(bs.price(spot, strike, years, RATE, VOL, sign)), 0.0))
    chain = ChainSnapshot("TEST", spot, asof, pd.DataFrame(rows, columns=LEG_COLUMNS), "test")
    return analyse(chain, dict.fromkeys(expiries, 65), config)


def move(config, calendar, asof, **kwargs):
    return intraday.expected_move(legs(config, asof, **kwargs).legs, SPOT, asof, calendar, RATE, config.intraday)


def test_sessions_skip_weekends_and_holidays(calendar):
    assert intraday.sessions_after(CLOSE, MONTHLY, calendar) == 5  # 22, 23, 24, 28 and 29 December
    assert intraday.session_left(CLOSE, calendar) == 0
    assert intraday.session_left(CLOSE.replace(hour=9, minute=15), calendar) == 1
    assert intraday.session_left(CLOSE.replace(hour=12, minute=22, second=30), calendar) == pytest.approx(0.5)
    assert intraday.session_left(datetime(2026, 12, 25, 11, tzinfo=IST), calendar) == 0


def test_after_the_close_the_move_covers_the_next_session(config, calendar):
    result = move(config, calendar, CLOSE)
    daily = SPOT * VOL * (1 / 365) ** 0.5  # one day of variance left, and one session to put it in
    assert result.iv == pytest.approx(VOL, abs=1e-4)
    assert result.daily == pytest.approx(daily, rel=1e-3)
    assert result.points == pytest.approx(daily * config.intraday.move_scale, rel=1e-3) and result.next_session


def test_the_band_narrows_through_the_day(config, calendar):
    day = datetime(2026, 12, 23, tzinfo=IST)
    points = [move(config, calendar, day.replace(hour=h, minute=15), expiries=(MONTHLY,)).points for h in (9, 11, 13, 15)]
    assert points == sorted(points, reverse=True) and points[-1] < points[0] / 2


def test_expiry_day_puts_all_the_variance_in_today(config, calendar):
    noon = datetime(2026, 12, 22, 12, 0, tzinfo=IST)
    left = SPOT * VOL * years_to_expiry(WEEKLY, noon) ** 0.5
    scale = config.intraday.move_scale / config.intraday.session_share**0.5
    assert move(config, calendar, noon).points == pytest.approx(left * scale, rel=1e-3)
    late = move(config, calendar, noon.replace(hour=15))  # the last half hour uses the next expiry instead
    assert late.daily == pytest.approx(SPOT * VOL * (7.02 / 365 / 4.1) ** 0.5, rel=0.03)


def test_split_adds_up_and_the_ratio_stays_in_range(config):
    split = intraday.split_by_expiry(legs(config).legs)
    for field in ("net", "gross"):
        assert split["nearest"][field] + split["later"][field] == pytest.approx(split["all"][field])
    assert all(-1 <= part["ratio"] <= 1 for part in split.values())
    assert intraday.balance(pd.Series([5.0, 5.0]))["ratio"] == 1
    assert intraday.balance(pd.Series([0.0]))["ratio"] == 0


def test_monthly_is_the_last_expiry_of_its_month():
    listed = [WEEKLY, MONTHLY, date(2027, 1, 5), date(2027, 1, 25)]
    assert [intraday.is_monthly(day, listed) for day in listed] == [False, True, False, True]


def test_neutral_zone_covers_a_usual_move_and_no_more(config):
    result = legs(config)
    width = intraday.neutral_width(result.legs, SPOT, RATE, config.intraday)
    base = intraday.balance(result.legs["gex"])["ratio"]
    after = intraday.ratio_at(result.legs, SPOT * (1 + config.intraday.spot_move), RATE)[0]
    assert intraday.ratio_at(result.legs, SPOT, RATE)[0] == pytest.approx(base)
    assert abs(after - base) <= width < 0.5
    config.intraday.spot_move = config.intraday.iv_move = 0.0
    assert intraday.neutral_width(result.legs, SPOT, RATE, config.intraday) == pytest.approx(0, abs=1e-12)


def test_zero_gamma_range_is_where_the_ratio_is_neutral(config):
    result = legs(config)
    low, high = intraday.zero_gamma_range(result.legs, result.levels.flip, 0.05, RATE)
    assert low < result.levels.flip < high
    assert np.abs(intraday.ratio_at(result.legs, [low, high], RATE)) == pytest.approx([0.05, 0.05], abs=2e-3)
    assert intraday.zero_gamma_range(result.legs, None, 0.05, RATE) == (None, None)
    wide = intraday.zero_gamma_range(result.legs, result.levels.flip, 2.0, RATE)  # never leaves the zone
    assert wide == pytest.approx((result.levels.flip * 0.9, result.levels.flip * 1.1))
