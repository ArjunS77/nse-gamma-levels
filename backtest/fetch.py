"""Step 0: download what the test needs into a folder of its own.

  python backtest/fetch.py DATA

DATA/bhav   NSE's end-of-day files for every trading day in the meter's history
DATA/work   1-minute NIFTY, BANKNIFTY and India VIX bars in continuous trading (Upstox's public history, and Yahoo
            for days it does not have yet), and earlier daily closes (Yahoo)

Files already there are kept, so it can be run again after a failure.
"""

from __future__ import annotations

import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gex import meter  # noqa: E402
from gex.config import load_config  # noqa: E402
from gex.nse_client import NSEClient  # noqa: E402

UPSTOX = "https://api.upstox.com/v2/historical-candle/NSE_INDEX%7C{}/1minute/{}/{}"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{}?interval={}&range={}"
NAMES = {"NIFTY": ("Nifty 50", "^NSEI"), "BANKNIFTY": ("Nifty Bank", "^NSEBANK"), "vix": ("India VIX", "^INDIAVIX")}
LONGER_SESSION = "2026-12-07"  # continuous trading runs to 15:30 from here on, and stopped at 15:15 before


def get(url: str) -> dict:
    response = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=60)
    response.raise_for_status()
    time.sleep(0.5)
    return response.json()


def upstox(name: str, first: date, last: date) -> pd.DataFrame:
    rows, start = [], first
    while start <= last:
        end = min(start + timedelta(days=27), last)
        rows += [row[:5] for row in get(UPSTOX.format(quote(name), end, start))["data"]["candles"]]
        start = end + timedelta(days=1)
    bars = pd.DataFrame(rows, columns=list("tohlc"))
    return bars.assign(t=pd.to_datetime(bars["t"]).dt.tz_localize(None))


def yahoo(ticker: str, interval: str, span: str) -> pd.DataFrame:
    result = get(YAHOO.format(quote(ticker), interval, span))["chart"]["result"][0]
    prices = result["indicators"]["quote"][0]
    times = pd.to_datetime(result["timestamp"], unit="s", utc=True).tz_convert("Asia/Kolkata").tz_localize(None)
    columns = {short: prices[name] for short, name in zip("ohlc", ("open", "high", "low", "close"))}
    return pd.DataFrame({"t": times, **columns}).dropna()


def continuous(bars: pd.DataFrame, days: set[str]) -> pd.DataFrame:
    """Only trading days in the history, without the closing auction."""
    bars = bars.assign(t=bars["t"].dt.floor("min")).drop_duplicates("t").sort_values("t")
    bars["day"], clock = bars["t"].dt.strftime("%Y-%m-%d"), bars["t"].dt.strftime("%H:%M")
    end = bars["day"].map(lambda day: "15:30" if day >= LONGER_SESSION else "15:15")
    return bars[bars["day"].isin(days) & (clock >= "09:15") & (clock < end)].reset_index(drop=True)


def main() -> None:
    data, config = Path(sys.argv[1]), load_config()
    for folder in ("bhav", "work"):
        (data / folder).mkdir(parents=True, exist_ok=True)
    days = sorted({day for day, _ in meter.read_history(ROOT / "site/data" / meter.HISTORY_FILE)})
    client = NSEClient(config)
    for day in days:
        path = data / "bhav" / f"{day}.zip"
        if not path.exists():
            path.write_bytes(client.bhavcopy(date.fromisoformat(day)))
            time.sleep(config.pause_seconds)
    first, last = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    for symbol, (name, ticker) in NAMES.items():
        bars = continuous(upstox(name, first, last), set(days))
        missing = set(days) - set(bars["day"])
        if missing and symbol != "vix":
            bars = pd.concat([bars, continuous(yahoo(ticker, "1m", "5d"), missing)], ignore_index=True)
        bars.to_pickle(data / "work" / ("vix.pkl" if symbol == "vix" else f"cont_{symbol}.pkl"))
        print(symbol, bars["day"].nunique(), "of", len(days), "days of 1-minute bars")
        if symbol != "vix":
            daily = yahoo(ticker, "1d", "1y")
            closes = daily.set_index(daily["t"].dt.strftime("%Y-%m-%d"))["c"]
            closes[~closes.index.duplicated(keep="last")].to_pickle(data / "work" / f"daily_{symbol}.pkl")


if __name__ == "__main__":
    main()
