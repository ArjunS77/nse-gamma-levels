"""The Net GEX Meter: net GEX as a share of total GEX, and where that ranks among similar past days.

update_site.py keeps one row per index per trading day, and backfill.py adds missed days. build_site.py
turns the rows into a reading each time the site is published. Standard library only, because publishing
installs nothing.
"""

from __future__ import annotations

import csv
from pathlib import Path

HISTORY_FILE = "net_gex_history.csv"
FIELDS = [
    "date", "symbol", "chain_time", "spot", "sessions_to_expiry",
    "net_gex_nearest", "gross_gex_nearest", "net_gex_all", "gross_gex_all", "source",
]  # fmt: skip
LIVE, END_OF_DAY = "live", "end-of-day file"

ZONES = {
    "negative": ("Negative gamma", "Put GEX outweighs call GEX by more than it usually changes in half an hour."),
    "neutral": ("Neutral", "Too close to zero to call. A usual half-hour move could change the sign."),
    "positive": ("Positive gamma", "Call GEX outweighs put GEX by more than it usually changes in half an hour."),
}

History = dict[tuple[str, str], dict[str, str]]  # (date, symbol) -> one row of the CSV


def read_history(path: Path) -> History:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as handle:
        return {(row["date"], row["symbol"]): row for row in csv.DictReader(handle)}


def is_complete(row: dict[str, str] | None) -> bool:
    """Rows written before total GEX was recorded cannot be ranked, so backfill.py replaces them."""
    return bool(row and row.get("gross_gex_nearest") and row.get("sessions_to_expiry"))


def record(path: Path, symbol: str, views: dict[str, dict], source: str = LIVE) -> None:
    """Save the day's net and total GEX. A later run on the same day replaces the earlier values."""
    history = read_history(path)
    near = views["nearest"]
    key = (near["chain_time"][:10], symbol)
    row = history.get(key, {})
    if is_complete(row) and row["chain_time"] > near["chain_time"]:
        return
    new = {"date": key[0], "symbol": symbol, "source": source}
    new |= {field: near[field] for field in ("chain_time", "spot", "sessions_to_expiry")}
    for name, view in views.items():
        new |= {f"net_gex_{name}": view["net_gex"], f"gross_gex_{name}": view["gross_gex"]}
    history[key] = {**row, **new}  # keeps the day's earlier all-expiries value if this run has none
    temporary = path.with_suffix(".tmp")
    with open(temporary, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, FIELDS, restval="", lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(history[key] for key in sorted(history))
    temporary.replace(path)


def percentile(past: list[float], value: float) -> int | None:
    """0 if `value` is the lowest, 100 if it is the highest. Equal values count as half below."""
    if not past:
        return None
    below = sum(other < value for other in past) + sum(other == value for other in past) / 2
    return round(100 * below / len(past))


def similar_days(past: list[tuple[float, float]], sessions: float, enough: int) -> tuple[list[float], list[int]]:
    """The ratios of past days about as far from expiry, and the fewest and most sessions they had left.

    `past` holds (sessions to expiry, ratio). Starts with days within one session of today's count, and widens
    a session at a time until there are `enough`.
    """
    reach = 1
    while True:
        chosen = [(days, ratio) for days, ratio in past if abs(days - sessions) <= reach]
        if len(chosen) >= enough or len(chosen) == len(past):
            counts = [round(days) for days, _ in chosen]
            return [ratio for _, ratio in chosen], [min(counts), max(counts)] if counts else []
        reach += 1


def reading(history: History, symbol: str, name: str, view: dict, lookback: int, enough: int) -> dict:
    """The meter for one view: its zone now, and its rank among similar days before it."""
    ratio, width = view["ratio"], view["neutral_width"]
    zone = "neutral" if abs(ratio) <= width else "positive" if ratio > 0 else "negative"
    title, text = ZONES[zone]
    past = [
        (float(row["sessions_to_expiry"]), float(row[f"net_gex_{name}"]) / float(row[f"gross_gex_{name}"]))
        for (day, owner), row in sorted(history.items())
        if owner == symbol and day < view["chain_time"][:10] and is_complete(row) and row[f"gross_gex_{name}"]
    ][-(lookback - 1) :]
    ratios, sessions = similar_days(past, view["sessions_to_expiry"], enough)
    return {
        "zone": zone, "name": title, "text": text,
        "percentile": percentile(ratios, ratio), "days": len(ratios), "sessions": sessions,
    }  # fmt: skip
