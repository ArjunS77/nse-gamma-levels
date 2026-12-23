"""Black-Scholes price, gamma and implied volatility (vectorised, no dividends).

Volatility is a decimal here (0.12 = 12%). `sign` is +1 for calls and -1 for puts.
"""

from __future__ import annotations

import numpy as np
from scipy.special import ndtr

IV_LOW, IV_HIGH = 0.005, 5.0


def _d1(spot, strike, years, rate, vol):
    return (np.log(spot / strike) + (rate + 0.5 * vol**2) * years) / (vol * np.sqrt(years))


def price(spot, strike, years, rate, vol, sign):
    d1 = _d1(spot, strike, years, rate, vol)
    d2 = d1 - vol * np.sqrt(years)
    return sign * (spot * ndtr(sign * d1) - strike * np.exp(-rate * years) * ndtr(sign * d2))


def call_delta(spot, strike, years, rate, vol):
    """From 0 (far above spot) to 1 (far below). The put's delta is this minus 1."""
    return ndtr(_d1(spot, strike, years, rate, vol))


def gamma(spot, strike, years, rate, vol):
    """Change in delta per one-point move in spot. The same for calls and puts."""
    d1 = _d1(spot, strike, years, rate, vol)
    return np.exp(-0.5 * d1**2) / (np.sqrt(2 * np.pi) * spot * vol * np.sqrt(years))


def implied_vol(option_price, spot, strike, years, rate, sign):
    """Solve for volatility by bisection. NaN where no volatility gives that price."""
    option_price, strike, years, sign = np.broadcast_arrays(
        *(np.asarray(x, dtype=float) for x in (option_price, strike, years, sign))
    )
    low = np.full(option_price.shape, IV_LOW)
    high = np.full(option_price.shape, IV_HIGH)
    solvable = (option_price > price(spot, strike, years, rate, low, sign)) & (
        option_price < price(spot, strike, years, rate, high, sign)
    )
    for _ in range(60):
        mid = (low + high) / 2
        too_low = price(spot, strike, years, rate, mid, sign) < option_price
        low, high = np.where(too_low, mid, low), np.where(too_low, high, mid)
    return np.where(solvable, (low + high) / 2, np.nan)
