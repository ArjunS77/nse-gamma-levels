"""The sessions under test: each with the levels of the close before it, and its own 1-minute prices."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

SYMBOLS, SIDES = ("NIFTY", "BANKNIFTY"), ("call", "put")
OPEN, CLOSE, AUCTION_CLOSE = "09:15", "15:30", "15:15"
AUCTION_FROM = "2026-08-03"  # continuous trading ends at 15:15 from here on
MINUTES = 375


def bars_by_day(path: Path) -> dict[str, np.ndarray]:
    """{day: open, high, low, close by minute}, in continuous trading, without broken or special sessions."""
    bars = pd.read_pickle(path)
    clock, bars["day"] = bars["t"].dt.strftime("%H:%M"), bars["t"].dt.strftime("%Y-%m-%d")
    last = np.where(bars["day"] >= AUCTION_FROM, AUCTION_CLOSE, CLOSE)
    bars = bars[(clock >= OPEN) & (clock < last)]
    found = {}
    for day, table in bars.groupby("day"):
        length = MINUTES if day < AUCTION_FROM else MINUTES - 15
        if len(table) >= 0.95 * length and (table["h"] == table["l"]).sum() <= 30:
            found[day] = table[["o", "h", "l", "c"]].to_numpy().T
    return found


class Sessions:
    """`rows[symbol]` has one row per session, in order, with `day` and the previous close's levels."""

    def __init__(self, folder: Path):
        self.bars = {symbol: bars_by_day(folder / "prices" / f"{symbol}.pkl") for symbol in SYMBOLS}
        levels = pd.read_pickle(folder / "levels.pkl").rename(columns={"day": "close_day"})
        closes = sorted(levels["close_day"].unique())
        days = sorted(set(self.bars["NIFTY"]) & set(self.bars["BANKNIFTY"]))
        before = {day: closes[np.searchsorted(closes, day) - 1] for day in days if day > closes[0]}
        self.rows = {}
        for symbol, table in levels.groupby("symbol"):
            table = table.set_index("close_day")
            rows = pd.DataFrame({"day": list(before), "close_day": list(before.values())})
            self.rows[symbol] = rows.join(table, on="close_day")
        usable = np.logical_and.reduce([rows["em"].notna() for rows in self.rows.values()])
        self.rows = {symbol: rows[usable].reset_index(drop=True) for symbol, rows in self.rows.items()}
        self.days = self.rows["NIFTY"]["day"].tolist()

    def period(self, name: str) -> slice:
        """The first two thirds for development, the last third for the final check."""
        cut = round(len(self.days) * 2 / 3)
        return slice(0, cut) if name == "development" else slice(cut, None)
