"""Lot sizes and market holidays: from NSE once a day, then cache, then config."""

from __future__ import annotations

import json
from datetime import date

from .clock import MarketCalendar, now_ist
from .config import Config
from .nse_client import NSEClient, NSEError


def _daily(config: Config, name: str, fetch) -> tuple[object | None, str]:
    """Return (data, origin). Origin is 'NSE', 'cache' (an earlier day) or 'none'."""
    path = config.cache_dir / f"{name}.json"
    today = now_ist().date().isoformat()
    cached = None
    if path.exists():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            if cached["fetched"] == today:
                return cached["data"], "NSE"
        except (ValueError, KeyError, TypeError):
            cached = None
    try:
        data = fetch()
    except NSEError:
        return (cached["data"], "cache") if cached else (None, "none")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fetched": today, "data": data}), encoding="utf-8")
    return data, "NSE"


def lot_sizes_for(
    config: Config, client: NSEClient, symbol: str, expiries: list[date]
) -> tuple[dict[date, int], str | None]:
    """Lot size per expiry, plus a warning if NSE's own figure was not available."""
    table, origin = _daily(config, "lot_sizes", client.lot_sizes) if config.use_nse_lot_sizes else ({}, "config")
    by_month = (table or {}).get(symbol, {})
    backup = config.lot_sizes.get(symbol)
    sizes, from_backup = {}, False
    for expiry in expiries:
        size = by_month.get(expiry.strftime("%b-%y").upper())
        if size is None:
            if backup is None:
                raise ValueError(f"No lot size for {symbol}. Add it under [lot_sizes] in config.toml.")
            size, from_backup = backup, True
        sizes[expiry] = size
    if from_backup and config.use_nse_lot_sizes:
        return sizes, f"Lot size {backup} for {symbol} came from config.toml, not NSE. Check it is current."
    if origin == "cache":
        return sizes, "Lot sizes came from an earlier day's cache because NSE did not answer."
    return sizes, None


def market_calendar(config: Config, client: NSEClient) -> tuple[MarketCalendar, str | None]:
    data, origin = _daily(config, "holidays", lambda: [d.isoformat() for d in client.holidays()])
    holidays = {date.fromisoformat(d) for d in data or []} | config.extra_holidays
    warning = None
    if origin == "none":
        warning = "NSE's holiday list was not available, so only weekends count as closed days."
    return MarketCalendar(config.market_open, config.market_close, holidays), warning
