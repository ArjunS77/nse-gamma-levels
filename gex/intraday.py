"""Levels for the current day, and how far net GEX can be trusted.

Everything here works on the `legs` table that levels.analyse() returns, which already has one implied
volatility per strike and the gamma of every option.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

import numpy as np
import pandas as pd

from .clock import MarketCalendar, expiry_datetime
from .levels import CRORE, ONE_PERCENT, gamma_flips, total_gex

LAST_HOUR = 60  # minutes; an expiry this close no longer has a usable at-the-money volatility


# ---- Expected move ----


@dataclass
class ExpectedMove:
    iv: float  # at-the-money, decimal
    daily: float  # points: one standard deviation over one trading day
    rest: float  # points: the same for what is left of today's session (0 once it has closed)


def session_left(moment: datetime, calendar: MarketCalendar) -> float:
    """The share of today's session still to come, from 1 before the open to 0 after the close."""
    if not calendar.is_trading_day(moment.date()):
        return 0.0
    opens, closes = (datetime.combine(moment.date(), t, moment.tzinfo) for t in (calendar.open, calendar.close))
    return float(np.clip((closes - moment) / (closes - opens), 0, 1))


def sessions_left(expiry: date, moment: datetime, calendar: MarketCalendar) -> float:
    """Trading sessions until expiry, counting today as the part that is left."""
    later = pd.date_range(moment.date(), expiry)[1:]
    return session_left(moment, calendar) + sum(calendar.is_trading_day(day.date()) for day in later)


def atm_iv(legs: pd.DataFrame, spot: float, expiry: date) -> float:
    curve = legs[(legs["expiry"] == expiry) & legs["iv"].notna()].groupby("strike")["iv"].first()
    return float(np.interp(spot, curve.index, curve.values)) if len(curve) else float("nan")


def expected_move(legs: pd.DataFrame, spot: float, moment: datetime, calendar: MarketCalendar) -> ExpectedMove:
    """Spread the variance priced in until expiry evenly over the trading sessions left.

    Working from sessions rather than calendar days keeps weekends and holidays from distorting it.
    """
    expiries = sorted(legs["expiry"].unique())
    usable = [e for e in expiries if (expiry_datetime(e) - moment).total_seconds() > LAST_HOUR * 60]
    expiry = (usable or expiries)[0]
    iv = atm_iv(legs, spot, expiry)
    years = float(legs.loc[legs["expiry"] == expiry, "years"].iloc[0])
    daily = spot * iv * np.sqrt(years / max(sessions_left(expiry, moment, calendar), 1e-6))
    return ExpectedMove(iv, float(daily), float(daily * np.sqrt(session_left(moment, calendar))))


# ---- Levels ----


def ranked(net: pd.Series, spot: float, side: str, reach: float | None = None) -> pd.Series:
    """Candidate walls on one side of spot, strongest first. `reach` limits how far away, in points."""
    size = net[net.index >= spot] if side == "call" else -net[net.index <= spot]
    if reach is not None:
        size = size[abs(size.index - spot) <= reach]
    return size[size > 0].sort_values(ascending=False, kind="stable")


@dataclass
class Level:
    strike: float
    share: float  # of the absolute net GEX within one expected daily move of the strike
    lead: float  # its size over the next strike's; infinite if there is no other


def best_level(net: pd.Series, spot: float, side: str, near: float, reach: float | None = None) -> Level | None:
    order = ranked(net, spot, side, reach)
    if order.empty:
        return None
    strike = float(order.index[0])
    around = net[abs(net.index - strike) <= near].abs().sum()
    lead = order.iloc[0] / order.iloc[1] if len(order) > 1 else float("inf")
    return Level(strike, float(order.iloc[0] / around), float(lead))


def activity(legs: pd.DataFrame, spot: float) -> pd.DataFrame:
    """Gamma-weighted change in open interest since the previous close, by strike, in Rs crore per 1%.

    Positive means contracts were added and negative means they were closed. `size` ignores direction.
    """
    change = spot**2 * legs["gamma"] * legs["chg_oi"] * legs["lot_size"] * ONE_PERCENT / CRORE
    table = change.groupby([legs["strike"], legs["side"]]).sum().unstack(fill_value=0.0)
    table = table.reindex(columns=["CE", "PE"], fill_value=0.0).rename(columns={"CE": "calls", "PE": "puts"})
    table["size"] = table["calls"].abs() + table["puts"].abs()
    return table


# ---- Net GEX ----


def split_by_expiry(legs: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Net and gross GEX for the nearest expiry, all of them, and all but the nearest."""
    near = legs["expiry"] == legs["expiry"].min()
    parts = {"nearest": legs[near], "all": legs, "later": legs[~near]}
    return {name: balance(part["gex"]) for name, part in parts.items()}


def balance(gex: pd.Series) -> dict[str, float]:
    """`ratio` runs from -1 (all put GEX) to +1 (all call GEX)."""
    net, gross = float(gex.sum()), float(gex.abs().sum())
    return {"net": net, "gross": gross, "ratio": net / gross if gross else 0.0}


def is_monthly(expiry: date, expiries: list[date]) -> bool:
    """The last expiry NSE lists in a calendar month is that month's monthly expiry."""
    return not any(e > expiry and (e.year, e.month) == (expiry.year, expiry.month) for e in expiries)


@dataclass
class Wobble:
    ratio_width: float  # the most the ratio moves, so readings within this of zero are neutral
    net_low: float
    net_high: float
    flip_low: float | None
    flip_high: float | None


def wobble(
    legs: pd.DataFrame, spot: float, rate: float, spot_move: float, iv_move: float, range_pct: float, step_pct: float
) -> Wobble:
    """Recalculate after small moves in spot and IV (both as fractions, up and down, alone and together).

    When spot moves, the volatility of each strike may stay put or may slide along with spot. Which one
    happens is not known in advance, so both are included.
    """
    live = legs[(legs["oi"] > 0) & legs["iv"].notna()]
    base = balance(live["gex"])["ratio"]
    crossings = gamma_flips(live, spot, rate, range_pct, step_pct)
    flip = min(crossings, key=lambda level: abs(level - spot)) if crossings else None
    nets, ratios, flips = [], [], []
    for slide in (-spot_move, 0.0, spot_move):
        moved = slid(live, slide)
        for scale in (1 - iv_move, 1.0, 1 + iv_move):
            moved["iv"] = moved["iv_slid"] * scale
            for at in {spot * (1 + slide)} if slide else {spot * (1 + s) for s in (-spot_move, 0.0, spot_move)}:
                calls, puts = (total_gex(moved[moved["sign"] == sign], at, rate)[0] for sign in (1, -1))
                nets.append(calls + puts)
                ratios.append((calls + puts) / (calls - puts))
            if flip is not None:
                near = gamma_flips(moved, spot, rate, range_pct, step_pct)
                flips += [min(near, key=lambda level: abs(level - flip))] if near else []
    return Wobble(
        ratio_width=max(abs(ratio - base) for ratio in ratios),
        net_low=min(nets), net_high=max(nets),
        flip_low=min(flips) if flips else None, flip_high=max(flips) if flips else None,
    )  # fmt: skip


def slid(legs: pd.DataFrame, move: float) -> pd.DataFrame:
    """Adds `iv_slid`: each expiry's volatility curve shifted along the strikes by `move`."""
    out = legs.copy()
    out["iv_slid"] = out["iv"]
    if move:
        for _, group in legs.groupby("expiry"):
            curve = group.groupby("strike")["iv"].first()
            out.loc[group.index, "iv_slid"] = np.interp(group["strike"] / (1 + move), curve.index, curve.values)
    return out
