"""The Net GEX Meter: where an index's net GEX ranks among its own recent trading days.

update_site.py keeps one row per index per trading day, and backfill.py adds missed days. build_site.py
turns the rows into a reading each time the site is published. Standard library only, because publishing
installs nothing.
"""

from __future__ import annotations

import csv
from pathlib import Path

HISTORY_FILE = "net_gex_history.csv"
FIELDS = ["date", "symbol", "chain_time", "spot", "net_gex_nearest", "net_gex_all", "source"]
LIVE, END_OF_DAY = "live", "end-of-day file"

# A zone runs from the end of the one before it up to, but not including, its own end.
ZONES = [
    (10, "extreme-negative", "Extreme negative gamma",
     "Dealers amplify moves. Trend days more likely, bigger ranges, walls break more easily."),
    (30, "negative", "Negative gamma", ""),
    (70, "neutral", "Neutral", ""),
    (90, "positive", "Positive gamma", ""),
    (101, "extreme-positive", "Extreme positive gamma",
     "Dealers dampen moves. Choppy, range-bound, support and resistance hold better, pinning near big strikes."),
]  # fmt: skip

History = dict[tuple[str, str], dict[str, str]]  # (date, symbol) -> one row of the CSV


def read_history(path: Path) -> History:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as handle:
        return {(row["date"], row["symbol"]): row for row in csv.DictReader(handle)}


def record(path: Path, symbol: str, views: dict[str, dict], source: str = LIVE) -> None:
    """Save the day's net GEX. A later run on the same day replaces the earlier value."""
    history = read_history(path)
    chain_time = views["nearest"]["chain_time"]
    key = (chain_time[:10], symbol)
    row = history.get(key, {})
    if row and row["chain_time"] > chain_time:
        return
    new = {"date": key[0], "symbol": symbol, "chain_time": chain_time, "spot": views["nearest"]["spot"]}
    new["source"] = source
    new |= {f"net_gex_{name}": view["net_gex"] for name, view in views.items()}
    history[key] = {**row, **new}  # keeps the day's earlier all-expiries value if this run has none
    temporary = path.with_suffix(".tmp")
    with open(temporary, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, FIELDS, restval="", lineterminator="\n")
        writer.writeheader()
        writer.writerows(history[key] for key in sorted(history))
    temporary.replace(path)


def percentile(past: list[float], value: float) -> int | None:
    """0 if `value` is the lowest, 100 if it is the highest. Equal values count as half below."""
    if not past:
        return None
    below = sum(other < value for other in past) + sum(other == value for other in past) / 2
    return round(100 * below / len(past))


def reading(history: History, symbol: str, name: str, view: dict, lookback: int) -> dict:
    """The meter for one view. The lookback includes the view's own day."""
    today, column = view["chain_time"][:10], f"net_gex_{name}"
    past = [
        float(row[column])
        for (day, owner), row in sorted(history.items())
        if owner == symbol and day < today and row[column]
    ][-(lookback - 1) :]
    result = {"percentile": percentile(past, view["net_gex"]), "days": len(past) + 1, "lookback": lookback}
    if result["percentile"] is None:
        name, text = "Not enough history yet", "The needle appears once there are 2 trading days to compare."
        return {**result, "zone": None, "name": name, "text": text, "note": ""}
    _, zone, name, text = next(z for z in ZONES if result["percentile"] < z[0])
    note = ""
    if zone.endswith("negative") and view["net_gex"] >= 0:
        note = "Net GEX is still above zero. This zone means it is low compared with this index's recent days."
    elif zone.endswith("positive") and view["net_gex"] < 0:
        note = "Net GEX is below zero. This zone means it is high compared with this index's recent days."
    return {**result, "zone": zone, "name": name, "text": text, "note": note}
