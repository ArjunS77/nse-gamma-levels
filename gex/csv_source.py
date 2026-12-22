"""Reads option chain CSVs downloaded by hand from the NSE website.

The file has call columns on the left, STRIKE in the middle and put columns on the right.
It holds no spot price or timestamp, so those come from the command line or are estimated.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .chain import LEG_COLUMNS, ChainSnapshot
from .clock import IST, MarketCalendar, expiry_datetime, parse_expiry, years_to_expiry
from .config import Config

FIELDS = {"OI": "oi", "CHNG IN OI": "chg_oi", "VOLUME": "volume", "IV": "nse_iv", "LTP": "ltp"}
DATE_IN_NAME = re.compile(r"(\d{1,2}-[A-Za-z]{3}-\d{4})")

EXPORT_STEPS = """How to export an option chain CSV from NSE:
  1. Open https://www.nseindia.com/option-chain in your browser. (It may move you to
     nseindia.in, which is also NSE's own site.)
  2. On the "Equity Stock" tab, under "View Options Contracts for", choose {symbol}.
  3. Under "Expiry Date", choose the expiry you want and wait for the table to reload.
     After an expiry day's close the page still opens on the expired date, so check this.
     Leave "Strike Price" on "Select".
  4. Note the "Underlying Index" value and the "As on" time shown above the table.
     The CSV does not include either.
  5. Click "Download (.csv)" at the top right of the table.
  6. Move the file, keeping its name (such as option-chain-ED-{symbol}-29-Dec-2026.csv), to:
     {folder}
  7. Run, with your own file name, index value and time:
     python main.py --symbol {symbol} --csv "data/manual_csv/option-chain-ED-{symbol}-29-Dec-2026.csv" --spot 12345.60 --asof "2026-12-22 15:30"
     Without --spot, the index value is estimated from call and put prices.
     Without --asof, the time the file was saved is used."""


class CSVError(RuntimeError):
    """A CSV is missing or is not an NSE option chain."""


def export_steps(symbol: str, config: Config) -> str:
    return EXPORT_STEPS.format(symbol=symbol, folder=config.manual_csv_dir)


def symbol_from_name(path: Path) -> str | None:
    match = re.search(r"option-chain-ED-([A-Z0-9]+)", path.name, re.IGNORECASE)
    return match.group(1).upper() if match else None


def expiry_from_name(path: Path) -> date | None:
    match = DATE_IN_NAME.search(path.name)
    return parse_expiry(match.group(1)) if match else None


def newest_files(symbol: str, folder: Path) -> dict[date, Path]:
    """The most recently saved CSV for each expiry of a symbol."""
    files = [p for p in folder.glob("*.csv") if symbol_from_name(p) == symbol and expiry_from_name(p)]
    return {expiry_from_name(p): p for p in sorted(files, key=lambda p: p.stat().st_mtime)}


def _number(text: str) -> float:
    cleaned = text.replace(",", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return 0.0  # NSE writes "-" for empty cells


def parse_file(path: Path, expiry: date) -> pd.DataFrame:
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as handle:
        rows = [[" ".join(cell.split()) for cell in row] for row in csv.reader(handle)]
    header_at = next(
        (i for i, row in enumerate(rows) if any(c.upper().startswith("STRIKE") for c in row)), None
    )
    if header_at is None:
        raise CSVError(f"{path.name} has no STRIKE column, so it is not an NSE option chain CSV.")
    header = [cell.upper() for cell in rows[header_at]]
    middle = next(i for i, cell in enumerate(header) if cell.startswith("STRIKE"))
    columns = {
        "CE": {FIELDS[c]: i for i, c in enumerate(header) if i < middle and c in FIELDS},
        "PE": {FIELDS[c]: i for i, c in enumerate(header) if i > middle and c in FIELDS},
    }
    for side, found in columns.items():
        missing = set(FIELDS.values()) - set(found)
        if missing:
            raise CSVError(f"{path.name} is missing {side} columns: {', '.join(sorted(missing))}")
    legs = []
    for row in rows[header_at + 1 :]:
        strike = _number(row[middle]) if len(row) > middle else 0
        if strike <= 0:
            continue  # totals row or blank line
        for side, where in columns.items():
            cells = {name: _number(row[i]) if i < len(row) else 0.0 for name, i in where.items()}
            legs.append({"expiry": expiry, "strike": strike, "side": side, **cells})
    if not legs:
        raise CSVError(f"{path.name} has no option rows.")
    return pd.DataFrame(legs)[LEG_COLUMNS]


def estimate_spot(legs: pd.DataFrame, asof: datetime, rate: float) -> float:
    """Index level implied by put-call parity at the strikes nearest the money."""
    expiry = legs["expiry"].min()
    near = legs[(legs["expiry"] == expiry) & (legs["ltp"] > 0)]
    prices = near.pivot_table(index="strike", columns="side", values="ltp").dropna()
    if prices.empty or not {"CE", "PE"} <= set(prices.columns):
        raise CSVError("The spot price could not be estimated from the CSV. Pass it with --spot.")
    gap = prices["CE"] - prices["PE"]
    centre = gap.abs().idxmin()
    nearest = pd.Index(k for k in gap.abs().nsmallest(5).index if abs(k / centre - 1) < 0.01)
    discount = np.exp(-rate * years_to_expiry(expiry, asof))
    return round(float((gap[nearest] + nearest.to_numpy() * discount).median()), 2)


def load(
    symbol: str,
    files: dict[date, Path],
    config: Config,
    calendar: MarketCalendar,
    spot: float | None = None,
    asof: datetime | None = None,
) -> ChainSnapshot:
    notes = []
    if asof is None:
        saved = datetime.fromtimestamp(max(p.stat().st_mtime for p in files.values()), IST)
        asof = calendar.last_market_moment(saved)
        notes.append(
            f"The CSV has no timestamp. Using {asof:%d-%b-%Y %H:%M}, from when the file was saved."
        )
    live = {e: p for e, p in files.items() if expiry_datetime(e) > asof}
    if not live:
        raise CSVError(f"The {symbol} CSV is for an expiry that had passed by {asof:%d-%b-%Y %H:%M}.")
    legs = pd.concat([parse_file(p, e) for e, p in sorted(live.items())], ignore_index=True)
    if legs["oi"].sum() <= 0:
        raise CSVError(f"The {symbol} CSV has no open interest.")
    if spot is None:
        spot = estimate_spot(legs, asof, config.risk_free_rate)
        notes.append(f"Spot {spot:,.2f} is an estimate from call and put prices. Use --spot to set it.")
    names = ", ".join(p.name for p in live.values())
    return ChainSnapshot(symbol, spot, asof, legs, source=f"CSV ({names})", notes=notes)
