"""Turns an option chain into GEX per strike and the levels derived from it."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd
from scipy.optimize import brentq

from . import blackscholes as bs
from .chain import ChainSnapshot
from .clock import years_to_expiry
from .config import Config

CRORE = 1e7
ONE_PERCENT = 0.01


@dataclass
class Levels:
    net_gex: float  # Rs crore per 1% move in the index
    call_gex: float
    put_gex: float
    call_wall: float | None  # largest call GEX at or above spot
    call_wall_gex: float
    put_wall: float | None  # largest put GEX at or below spot
    put_wall_gex: float
    max_gamma: float | None  # most call and put GEX together, on either side of spot
    max_gamma_gex: float
    flip: float | None  # the zero crossing nearest to spot
    all_flips: list[float]
    max_pain: float
    pcr_oi: float
    pcr_volume: float


@dataclass
class GexResult:
    snapshot: ChainSnapshot
    lot_sizes: dict[date, int]
    legs: pd.DataFrame  # one row per option, with iv, iv_source, gamma and gex
    strikes: pd.DataFrame  # one row per strike: call_gex, put_gex, net_gex
    levels: Levels
    iv_mix: dict[str, float]  # share of open interest by where its IV came from


def analyse(snapshot: ChainSnapshot, lot_sizes: dict[date, int], config: Config) -> GexResult:
    rate, spot = config.risk_free_rate, snapshot.spot
    legs = snapshot.legs.copy()
    legs["sign"] = np.where(legs["side"] == "CE", 1.0, -1.0)
    legs["lot_size"] = legs["expiry"].map(lot_sizes).astype(float)
    legs["years"] = legs["expiry"].map(
        lambda e: years_to_expiry(e, snapshot.asof, config.min_minutes_to_expiry)
    )
    fill_iv(legs, spot, rate)
    legs["gamma"] = bs.gamma(spot, legs["strike"], legs["years"], rate, legs["iv"]).fillna(0.0)
    legs["gex"] = leg_gex(legs, spot, legs["gamma"])

    by_side = legs.pivot_table(index="strike", columns="side", values="gex", aggfunc="sum")
    by_side = by_side.reindex(columns=["CE", "PE"]).fillna(0.0)
    strikes = pd.DataFrame({"call_gex": by_side["CE"], "put_gex": by_side["PE"]})
    strikes["net_gex"] = strikes["call_gex"] + strikes["put_gex"]

    flips = gamma_flips(legs, spot, rate, config.flip_range_pct, config.flip_step_pct)
    calls, puts = legs[legs["side"] == "CE"], legs[legs["side"] == "PE"]
    call_wall, call_wall_gex = _largest(strikes.loc[strikes.index >= spot, "call_gex"])
    put_wall, put_wall_gex = _largest(strikes.loc[strikes.index <= spot, "put_gex"])
    max_gamma, max_gamma_gex = _largest(strikes["call_gex"] - strikes["put_gex"])
    levels = Levels(
        net_gex=strikes["net_gex"].sum(),
        call_gex=strikes["call_gex"].sum(),
        put_gex=strikes["put_gex"].sum(),
        call_wall=call_wall,
        call_wall_gex=call_wall_gex,
        put_wall=put_wall,
        put_wall_gex=put_wall_gex,
        max_gamma=max_gamma,
        max_gamma_gex=max_gamma_gex,
        flip=min(flips, key=lambda level: abs(level - spot)) if flips else None,
        all_flips=flips,
        max_pain=max_pain(legs),
        pcr_oi=_ratio(puts["oi"].sum(), calls["oi"].sum()),
        pcr_volume=_ratio(puts["volume"].sum(), calls["volume"].sum()),
    )
    iv_mix = (legs.groupby("iv_source")["oi"].sum() / legs["oi"].sum()).to_dict()
    return GexResult(snapshot, lot_sizes, legs, strikes, levels, iv_mix)


def _largest(gex: pd.Series) -> tuple[float | None, float]:
    """The strike with the most GEX by size, and that GEX. None if no strike has any."""
    size = gex.abs()
    if size.empty or size.max() <= 0:
        return None, 0.0
    strike = size.idxmax()
    return float(strike), float(gex[strike])


def leg_gex(legs: pd.DataFrame, spot: float, gamma) -> pd.Series:
    """spot^2 x gamma x OI x lot size x 0.01, in Rs crore; calls positive, puts negative."""
    return legs["sign"] * spot**2 * gamma * legs["oi"] * legs["lot_size"] * ONE_PERCENT / CRORE


def fill_iv(legs: pd.DataFrame, spot: float, rate: float) -> None:
    """Add `iv` (decimal) and `iv_source` columns, trying the best source first.

    1. nse           the IV NSE publishes for that option
    2. last price    solved from the last traded price
    3. other side    the call's or put's IV at the same strike and expiry
    4. interpolated  between neighbouring strikes of the same expiry
    """
    iv = (legs["nse_iv"] / 100).where(legs["nse_iv"] > 0)
    source = pd.Series(np.where(iv.notna(), "nse", ""), index=legs.index)

    def use(candidate: pd.Series, name: str) -> None:
        nonlocal iv
        take = iv.isna() & candidate.notna()
        iv = iv.where(~take, candidate)
        source[take] = name

    solved = bs.implied_vol(
        legs["ltp"], spot, legs["strike"], legs["years"], rate, legs["sign"]
    )
    use(pd.Series(solved, index=legs.index).where(legs["ltp"] > 0), "last price")
    # At this point each strike has at most one IV per side, so the mean of the group
    # is the other side's IV wherever this side has none.
    use(iv.groupby([legs["expiry"], legs["strike"]]).transform("mean"), "other side")
    for _, group in legs.groupby("expiry"):
        known = iv[group.index].dropna()
        if known.empty:
            continue
        curve = known.groupby(legs.loc[known.index, "strike"]).mean().sort_index()
        guess = np.interp(group["strike"], curve.index, curve.values)
        use(pd.Series(guess, index=group.index).reindex(legs.index), "interpolated")
    source[iv.isna()] = "none"
    legs["iv"], legs["iv_source"] = iv, source


def total_gex(legs: pd.DataFrame, spots, rate: float) -> np.ndarray:
    """Net GEX if the index were at each of `spots`, holding every option's IV and OI fixed."""
    live = legs[(legs["oi"] > 0) & legs["iv"].notna()]
    spots = np.atleast_1d(np.asarray(spots, dtype=float))[:, None]
    strike, years, vol, sign, oi, lot = (
        live[c].to_numpy(float) for c in ("strike", "years", "iv", "sign", "oi", "lot_size")
    )
    gammas = bs.gamma(spots, strike, years, rate, vol)
    return (sign * spots**2 * gammas * oi * lot).sum(axis=1) * ONE_PERCENT / CRORE


def gamma_flips(
    legs: pd.DataFrame, spot: float, rate: float, range_pct: float, step_pct: float
) -> list[float]:
    """Every spot price in the search range where total net GEX crosses zero."""
    steps = int(round(range_pct / step_pct))
    grid = spot * (1 + np.arange(-steps, steps + 1) * step_pct / 100)
    totals = total_gex(legs, grid, rate)
    crossings = []
    for i in np.flatnonzero(np.sign(totals[:-1]) * np.sign(totals[1:]) < 0):
        crossings.append(brentq(lambda s: total_gex(legs, s, rate)[0], grid[i], grid[i + 1], xtol=0.01))
    crossings += list(grid[totals == 0]) if np.any(totals != 0) else []
    return sorted(float(c) for c in crossings)


def max_pain(legs: pd.DataFrame) -> float:
    """The strike at which option holders in total would be paid the least at expiry."""
    settle = np.sort(legs["strike"].unique())
    payout = np.zeros(len(settle))
    for sign in (1.0, -1.0):
        side = legs[legs["sign"] == sign]
        intrinsic = np.maximum(sign * (settle[:, None] - side["strike"].to_numpy()), 0)
        payout += intrinsic @ (side["oi"] * side["lot_size"]).to_numpy()
    return float(settle[payout.argmin()])


def _ratio(top: float, bottom: float) -> float:
    return top / bottom if bottom else float("nan")
