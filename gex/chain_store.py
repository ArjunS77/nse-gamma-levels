"""Keeps every option chain the website fetches, because NSE does not publish past ones.

  data/chains/YYYY-MM-DD/NIFTY_HHMMSS.json.gz   one index at one chain time, with every expiry

Each file is gzipped JSON: symbol, chain_time, saved_at, spot, source, lot_sizes by expiry, and the
options as one list per column of LEG_COLUMNS. The folder is not committed; the README says why.
"""

from __future__ import annotations

import gzip
import json
import zlib
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from .chain import LEG_COLUMNS, ChainSnapshot
from .clock import IST, now_ist

NUMBERS = [column for column in LEG_COLUMNS if column not in ("expiry", "side")]


def save_chain(folder: Path, snapshot: ChainSnapshot, lot_sizes: dict[date, int]) -> None:
    """Save the chain, unless that chain time is already there. A failure is printed, never raised.

    The first copy is kept because it is what the page's levels used. NSE revises open interest in the
    evening without changing the closing chain's time. A copy is replaced only by one with more
    expiries, which happens when NSE did not return the later ones at first.
    """
    try:
        path = folder / f"{snapshot.asof:%Y-%m-%d}" / f"{snapshot.symbol}_{snapshot.asof:%H%M%S}.json.gz"
        if _expiries_saved(path) >= len(snapshot.expiries):
            return
        columns = {name: [_short(value) for value in snapshot.legs[name]] for name in NUMBERS}
        data = {
            "symbol": snapshot.symbol,
            "chain_time": snapshot.asof.isoformat(),
            "saved_at": now_ist().isoformat(timespec="seconds"),
            "spot": snapshot.spot,
            "source": snapshot.source,
            "lot_sizes": {expiry.isoformat(): lot_sizes[expiry] for expiry in snapshot.expiries},
            "legs": {
                "expiry": [expiry.isoformat() for expiry in snapshot.legs["expiry"]],
                "side": list(snapshot.legs["side"]),
                **columns,
            },
        }
        text = json.dumps(data, separators=(",", ":"), allow_nan=False)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")  # so a crash cannot leave half a file behind
        temporary.write_bytes(gzip.compress(text.encode()))
        temporary.replace(path)
    except Exception as error:  # whatever went wrong, the site's update matters more
        print(f"{snapshot.symbol}: the option chain was not saved ({type(error).__name__}: {error})")


def read_chain(path: Path) -> tuple[ChainSnapshot, dict[date, int]]:
    """A saved chain and its lot sizes, ready for levels.analyse."""
    data = _read(path)
    legs = pd.DataFrame(data["legs"])[LEG_COLUMNS]
    legs["expiry"] = legs["expiry"].map(date.fromisoformat)
    legs[NUMBERS] = legs[NUMBERS].astype(float)
    asof = datetime.fromisoformat(data["chain_time"]).astimezone(IST)
    lots = {date.fromisoformat(expiry): size for expiry, size in data["lot_sizes"].items()}
    return ChainSnapshot(data["symbol"], data["spot"], asof, legs, data["source"]), lots


def _read(path: Path) -> dict:
    return json.loads(gzip.decompress(path.read_bytes()))


def _expiries_saved(path: Path) -> int:
    """How many expiries the file has. 0 if there is no file, or it is damaged."""
    try:
        return len(_read(path)["lot_sizes"])
    except (OSError, EOFError, zlib.error, ValueError, KeyError):
        return 0


def _short(value: float) -> float | int:
    """Whole numbers without the '.0', which makes the files about 5% smaller."""
    return int(value) if float(value).is_integer() else float(value)
