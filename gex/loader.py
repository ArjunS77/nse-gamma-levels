"""Decides where a chain comes from and which expiries to use."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from . import csv_source
from .chain import ChainSnapshot
from .clock import MarketCalendar, expiry_datetime, now_ist, parse_expiry
from .config import Config
from .nse_client import NSEClient, NSEError


@dataclass
class Request:
    expiry: str = "nearest"  # "nearest", "all" or a date
    csv_files: list[Path] | None = None
    spot: float | None = None
    asof: datetime | None = None
    allow_csv_fallback: bool = True


def choose_expiries(available: list[date], choice: str, moment: datetime) -> list[date]:
    """Pick from the expiries that have not passed at `moment`."""
    live = [e for e in sorted(available) if expiry_datetime(e) > moment]
    if not live:
        raise ValueError("Every available expiry has passed.")
    if choice == "nearest":
        return live[:1]
    if choice == "all":
        return live
    wanted = parse_expiry(choice)
    if wanted not in live:
        options = ", ".join(f"{e:%d-%b-%Y}" for e in live)
        raise ValueError(f"No live expiry on {wanted:%d-%b-%Y}. Available: {options}")
    return [wanted]


def load_chain(
    symbol: str, request: Request, config: Config, client: NSEClient, calendar: MarketCalendar
) -> ChainSnapshot:
    if request.csv_files:
        return _from_given_csv(symbol, request, config, calendar)
    try:
        expiries = choose_expiries(client.expiries(symbol), request.expiry, now_ist())
        return client.chain(symbol, expiries)
    except NSEError as error:
        if not request.allow_csv_fallback:
            raise
        return _from_saved_csv(symbol, request, config, calendar, error)


def _from_given_csv(symbol, request, config, calendar) -> ChainSnapshot:
    files = {}
    for path in request.csv_files:
        if csv_source.symbol_from_name(path) not in (symbol, None):
            continue
        expiry = csv_source.expiry_from_name(path)
        if expiry is None:
            if request.expiry in ("nearest", "all"):
                raise ValueError(f"{path.name} has no expiry in its name. Add --expiry, e.g. 29-Dec-2026.")
            expiry = parse_expiry(request.expiry)
        files[expiry] = path
    if not files:
        raise csv_source.CSVError(f"None of the CSV files given are for {symbol}.")
    if request.expiry == "nearest":
        files = dict([min(files.items())])
    elif request.expiry != "all":
        wanted = parse_expiry(request.expiry)
        if wanted not in files:
            raise ValueError(f"None of the {symbol} CSV files given are for {wanted:%d-%b-%Y}.")
        files = {wanted: files[wanted]}
    return csv_source.load(symbol, files, config, calendar, request.spot, request.asof)


def _from_saved_csv(symbol, request, config, calendar, nse_error) -> ChainSnapshot:
    """NSE failed: use CSVs already in the manual folder, if any are still current."""
    files = csv_source.newest_files(symbol, config.manual_csv_dir)
    try:
        chosen = choose_expiries(list(files), request.expiry, now_ist())
    except ValueError:
        raise csv_source.CSVError(
            f"NSE did not return the {symbol} chain ({nse_error}),\n"
            f"and there is no usable CSV in {config.manual_csv_dir}.\n\n"
            + csv_source.export_steps(symbol, config)
        ) from nse_error
    snapshot = csv_source.load(
        symbol, {e: files[e] for e in chosen}, config, calendar, request.spot, request.asof
    )
    snapshot.notes.insert(0, f"NSE did not respond, so this uses a saved CSV. ({nse_error})")
    return snapshot
