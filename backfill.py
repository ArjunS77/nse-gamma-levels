"""Fills gaps in the Net GEX Meter's history from NSE's end-of-day files.

  python backfill.py              fill the last 90 trading days (the meter's lookback)
  python backfill.py --days 120   fill further back

Only days that are missing, or saved before total GEX was recorded, are filled. It is safe to run again. The files
have no implied volatility, so it is solved from each option's last price, as the calculator already does
when NSE gives none. For 22 December 2026 this came within 1% of the value from the live chain.
"""

from __future__ import annotations

import argparse
import io
import sys
import time
import zipfile
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from gex import intraday, meter
from gex.chain import LEG_COLUMNS, ChainSnapshot
from gex.clock import IST, MarketCalendar, expiry_datetime, now_ist
from gex.config import ROOT, Config, load_config
from gex.levels import analyse
from gex.nse_client import NotFound, NSEClient, NSEError
from gex.reference import market_calendar


def read_bhavcopy(content: bytes) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        table = pd.read_csv(archive.open(archive.namelist()[0]), low_memory=False)
    options = table[table["FinInstrmTp"] == "IDO"].copy()
    options["XpryDt"] = pd.to_datetime(options["XpryDt"]).dt.date
    return options


def chain_at_close(options: pd.DataFrame, symbol: str, day: date, config: Config) -> tuple[ChainSnapshot, dict]:
    """The chain and lot sizes at the close, without the contracts that expired at that moment."""
    asof = datetime.combine(day, config.market_close, IST)
    rows = options[options["TckrSymb"] == symbol]
    rows = rows[[expiry_datetime(expiry) > asof for expiry in rows["XpryDt"]]]
    if rows.empty:
        raise ValueError(f"no {symbol} options in the file for {day}")
    traded = rows["TtlTradgVol"] > 0
    legs = pd.DataFrame(
        {
            "expiry": rows["XpryDt"],
            "strike": rows["StrkPric"].astype(float),
            "side": rows["OptnTp"],
            "oi": rows["OpnIntrst"] / rows["NewBrdLotQty"],  # this file counts units, not contracts
            "chg_oi": rows["ChngInOpnIntrst"] / rows["NewBrdLotQty"],
            "volume": rows["TtlTradgVol"].astype(float),
            "ltp": rows["LastPric"].where(traded, 0.0),  # untraded contracts carry an old price
            "nse_iv": 0.0,
        }
    )[LEG_COLUMNS].reset_index(drop=True)
    lots = dict(zip(rows["XpryDt"], rows["NewBrdLotQty"].astype(int)))
    return ChainSnapshot(symbol, float(rows["UndrlygPric"].iloc[0]), asof, legs, "NSE end-of-day file"), lots


def day_views(chain: ChainSnapshot, lots: dict, config: Config, calendar: MarketCalendar) -> dict[str, dict]:
    first = chain.expiries[0]
    chains = {"nearest": replace(chain, legs=chain.legs[chain.legs["expiry"] == first]), "all": chain}
    views = {}
    for name, part in chains.items():
        balance = intraday.balance(analyse(part, lots, config).legs["gex"])
        views[name] = {
            "chain_time": chain.asof.isoformat(),
            "spot": chain.spot,
            "sessions_to_expiry": intraday.sessions_after(chain.asof, first, calendar),
            "net_gex": round(balance["net"], 2),
            "gross_gex": round(balance["gross"], 2),
        }
    return views


def fill(
    config: Config, client: NSEClient, calendar: MarketCalendar, path: Path, days: int, today: date, sleep=time.sleep
) -> int:
    """Make sure the `days` trading days up to `today` are recorded. Returns how many were added."""
    have = meter.read_history(path)
    added, covered, day = 0, 0, today
    while covered < days:
        missing = [symbol for symbol in config.symbols if not meter.is_complete(have.get((day.isoformat(), symbol)))]
        if not calendar.is_trading_day(day):
            pass
        elif not missing:
            covered += 1
        elif day < today:  # today's own value comes from the live updates
            try:
                options = read_bhavcopy(client.bhavcopy(day))
                for symbol in missing:
                    views = day_views(*chain_at_close(options, symbol, day, config), config, calendar)
                    meter.record(path, symbol, views, meter.END_OF_DAY)
                    print(f"{day} {symbol}: nearest {views['nearest']['net_gex']:+,.0f}, all {views['all']['net_gex']:+,.0f}")
                added += 1
                covered += 1
            except NotFound:
                print(f"{day}: NSE has no file, so it is treated as a market holiday")
            sleep(config.pause_seconds)
        day -= timedelta(days=1)
        if (today - day).days > days * 2 + 30:
            raise NSEError(f"Stopped at {day}: too many days have no file. Has NSE moved them?")
    return added


def main() -> int:
    config = load_config()
    parser = argparse.ArgumentParser(description="Fill gaps in the Net GEX Meter's history.")
    parser.add_argument("--days", type=int, default=config.meter_lookback_days, help="trading days to cover")
    parser.add_argument("--out", type=Path, default=ROOT / "site" / "data" / meter.HISTORY_FILE, help="CSV to fill")
    args = parser.parse_args()
    client = NSEClient(config)
    calendar, _ = market_calendar(config, client)
    try:
        added = fill(config, client, calendar, args.out, args.days, now_ist().date())
    except (NSEError, ValueError, OSError) as error:
        print(f"Stopped: {error}. The days already printed are saved. Run it again to continue.", file=sys.stderr)
        return 1
    print(f"Added {added} days to {args.out.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
