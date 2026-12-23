"""Levels that were tried and did not beat the baselines, so the site does not show them. See RESULTS.md."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from gex.levels import CRORE, ONE_PERCENT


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
