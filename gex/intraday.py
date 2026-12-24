"""The expected move for the rest of the day, and how far net GEX can be trusted.

Everything here works on the `legs` table that levels.analyse() returns, which already has one implied
volatility per strike and the gamma of every option. The settings come from backtest/ (see its RESULTS.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

import numpy as np
import pandas as pd

from .clock import MarketCalendar, expiry_datetime
from .config import IntradaySettings
from .levels import fill_iv, total_gex

LAST_HOUR = 3600  # seconds; an expiry this close no longer has a usable at-the-money volatility


# ---- Expected move ----


@dataclass
class ExpectedMove:
    iv: float  # at-the-money, decimal
    daily: float  # points: one standard deviation over a full day, close to close, as options price it
    points: float  # half-width of the band for the rest of today, or for all of the next session
    next_session: bool  # True once today's session is over


def session_left(moment: datetime, calendar: MarketCalendar) -> float:
    """The share of today's session still to come, from 1 before the open to 0 after the close."""
    if not calendar.is_trading_day(moment.date()):
        return 0.0
    opens, closes = (datetime.combine(moment.date(), t, moment.tzinfo) for t in (calendar.open, calendar.close))
    return float(np.clip((closes - moment) / (closes - opens), 0, 1))


def sessions_after(moment: datetime, expiry: date, calendar: MarketCalendar) -> int:
    """Trading sessions after today, up to and including expiry day."""
    return sum(calendar.is_trading_day(day.date()) for day in pd.date_range(moment.date(), expiry)[1:])


def atm_iv(legs: pd.DataFrame, spot: float, expiry: date, rate: float) -> float:
    """Solved from option prices, so that it always matches the time to expiry used here."""
    near = legs[(legs["expiry"] == expiry) & (abs(legs["strike"] - spot) < 0.02 * spot)]
    for start in (near.assign(nse_iv=0.0), near):
        fill_iv(start, spot, rate)
        curve = start[start["iv"].notna()].groupby("strike")["iv"].first()
        if len(curve):
            return float(np.interp(spot, curve.index, curve.values))
    return float("nan")


def expected_move(
    legs: pd.DataFrame, spot: float, moment: datetime, calendar: MarketCalendar, rate: float, settings: IntradaySettings
) -> ExpectedMove | None:
    """Spread the variance priced in until expiry over the sessions left, and take the rest of today's part.

    Working from sessions rather than calendar days keeps weekends and holidays from distorting it.
    """
    expiries = sorted(legs["expiry"].unique())
    usable = [e for e in expiries if (expiry_datetime(e) - moment).total_seconds() > LAST_HOUR]
    expiry = (usable or expiries)[0]
    iv = atm_iv(legs, spot, expiry, rate)
    times = np.linspace(0, 1, len(settings.move_shape))
    gone = 1 - session_left(moment, calendar)
    today = float(np.interp(gone, times, settings.move_shape))
    days = settings.session_share * today + sessions_after(moment, expiry, calendar)
    if not np.isfinite(iv) or days <= 0:
        return None
    years = float(legs.loc[legs["expiry"] == expiry, "years"].iloc[0])
    daily = float(spot * iv * np.sqrt(years / days))
    over = gone >= 1
    return ExpectedMove(iv, daily, settings.move_scale * daily * (1.0 if over else today**0.5), over)


# ---- Net GEX ----


def balance(gex: pd.Series) -> dict[str, float]:
    """`gross` adds call and put GEX together. `ratio` runs from -1 (all put GEX) to +1 (all call GEX)."""
    net, gross = float(gex.sum()), float(gex.abs().sum())
    return {"net": net, "gross": gross, "ratio": net / gross if gross else 0.0}


def split_by_expiry(legs: pd.DataFrame) -> dict[str, dict[str, float]]:
    """The balance of the nearest expiry, of all of them, and of all but the nearest."""
    near = legs["expiry"] == legs["expiry"].min()
    parts = {"nearest": legs[near], "all": legs, "later": legs[~near]}
    return {name: balance(part["gex"]) for name, part in parts.items()}


def is_monthly(expiry: date, expiries: list[date]) -> bool:
    """The last expiry NSE lists in a calendar month is that month's monthly expiry."""
    return not any(e > expiry and (e.year, e.month) == (expiry.year, expiry.month) for e in expiries)


def ratio_at(legs: pd.DataFrame, spots, rate: float) -> np.ndarray:
    """The net-to-total ratio if the index were at each of `spots`, with IV and OI fixed."""
    calls, puts = (total_gex(legs[legs["sign"] == sign], spots, rate) for sign in (1, -1))
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.nan_to_num((calls + puts) / (calls - puts))


def neutral_width(legs: pd.DataFrame, spot: float, rate: float, settings: IntradaySettings) -> float:
    """The most the ratio changes when spot and IV make their usual move between two updates of the page.

    A ratio closer to zero than this could change sign by the next update, so it counts as neutral. Spot and
    IV move up and down, alone and together. When spot moves, each strike's IV may stay put or slide along
    with spot, and nobody knows which in advance, so both are included.
    """
    live = legs[(legs["oi"] > 0) & legs["iv"].notna()]
    base = ratio_at(live, spot, rate)[0]
    moves = np.array([-1, 0, 1]) * settings.spot_move
    ratios = []
    for slide in moves:
        moved = slide_iv(live, slide)
        spots = spot * (1 + (moves if slide == 0 else np.array([slide])))
        for scale in (1 - settings.iv_move, 1.0, 1 + settings.iv_move):
            ratios.extend(ratio_at(moved.assign(iv=moved["iv"] * scale), spots, rate))
    return float(np.max(np.abs(np.array(ratios) - base)))


def slide_iv(legs: pd.DataFrame, move: float) -> pd.DataFrame:
    """Shift each expiry's volatility curve along the strikes by `move`, a fraction of spot."""
    out = legs.copy()
    for _, group in legs.groupby("expiry") if move else ():
        curve = group.groupby("strike")["iv"].first()
        out.loc[group.index, "iv"] = np.interp(group["strike"] / (1 + move), curve.index, curve.values)
    return out


def zero_gamma_range(legs: pd.DataFrame, flip: float | None, width: float, rate: float, limit: float = 0.1):
    """The index levels around zero gamma where the ratio would be neutral. (None, None) without a zero gamma."""
    if flip is None:
        return None, None
    steps = np.linspace(0, limit, 201)
    ends = []
    for direction in (-1, 1):
        spots = flip * (1 + direction * steps)
        size = np.abs(ratio_at(legs, spots, rate))
        outside = np.flatnonzero(size > width)
        if not len(outside):
            ends.append(float(spots[-1]))
            continue
        i = outside[0]  # never 0, because the ratio is zero at the flip itself
        ends.append(float(np.interp(width, size[i - 1 : i + 1], spots[i - 1 : i + 1])))
    return ends[0], ends[1]
