"""The option chain in one common shape, whichever source it came from."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

# One row per option (a strike has a CE row and a PE row).
# oi is in contracts (lots), as NSE reports it. nse_iv is in percent, 0 when NSE has none.
LEG_COLUMNS = ["expiry", "strike", "side", "oi", "chg_oi", "volume", "ltp", "nse_iv"]


@dataclass
class ChainSnapshot:
    symbol: str
    spot: float
    asof: datetime
    legs: pd.DataFrame
    source: str
    notes: list[str] = field(default_factory=list)

    @property
    def expiries(self) -> list[date]:
        return sorted(self.legs["expiry"].unique())
