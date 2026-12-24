"""Step 0: download the older data into a folder outside the repository. It is never committed.

  python backtest/older/fetch.py DATA prices    1-minute index and India VIX bars, and official daily closes
  python backtest/older/fetch.py DATA options   NSE's end-of-day option files, newest first; safe to stop and restart

Options take about 20 minutes, because NSE is asked for less than two files a second.
"""

from __future__ import annotations

import io
import sys
import time
import zipfile
from datetime import date
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests

FIRST, LAST = "2021-12-31", "2026-08-12"
NEW_FORMAT = date(2024, 1, 1)
NSE = "https://nsearchives.nseindia.com/content"
UPSTOX = "https://api.upstox.com/v3/historical-candle"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart"
BARS = {"NIFTY": "NSE_INDEX|Nifty 50", "BANKNIFTY": "NSE_INDEX|Nifty Bank", "vix": "NSE_INDEX|India VIX"}
DAILY = {"NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK"}
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
           "Referer": "https://www.nseindia.com/"}  # fmt: skip
KEEP_NEW = ["TckrSymb", "XpryDt", "StrkPric", "OptnTp", "ClsPric", "LastPric", "UndrlygPric", "SttlmPric", "OpnIntrst",
            "ChngInOpnIntrst", "TtlTradgVol", "NewBrdLotQty"]  # fmt: skip


def get(session: requests.Session, url: str, fine=(200,)) -> requests.Response:
    for wait in (3, 8, 16, None):
        try:
            reply = session.get(url, timeout=40)
            if reply.status_code in fine:
                return reply
        except requests.RequestException:
            if wait is None:
                raise
        if wait:
            time.sleep(wait)
    reply.raise_for_status()
    raise RuntimeError(f"{url} answered {reply.status_code}")


def prices(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    for name, key in BARS.items():
        rows = []
        for month in pd.period_range(FIRST[:7], LAST[:7], freq="M")[1:]:
            first, last = month.start_time.date(), min(month.end_time.date(), date.fromisoformat(LAST))
            reply = get(session, f"{UPSTOX}/{quote(key)}/minutes/1/{last}/{first}")
            rows += [candle[:5] for candle in reply.json()["data"]["candles"]]
            time.sleep(0.25)
        bars = pd.DataFrame(rows, columns=list("tohlc"))
        bars["t"] = pd.to_datetime(bars["t"]).dt.tz_localize(None)
        bars.sort_values("t").drop_duplicates("t").reset_index(drop=True).to_pickle(out / f"{name}.pkl")
        print(name, len(bars), "bars", flush=True)
    for name, ticker in DAILY.items():
        found = get(session, f"{YAHOO}/{quote(ticker)}?interval=1d&range=10y").json()["chart"]["result"][0]
        days = pd.to_datetime(found["timestamp"], unit="s", utc=True).tz_convert("Asia/Kolkata").strftime("%Y-%m-%d")
        closes = pd.Series(found["indicators"]["quote"][0]["close"], index=days, name="c").dropna()
        closes[~closes.index.duplicated(keep="last")].to_pickle(out / f"daily_{name}.pkl")


def address(day: date) -> str:
    if day >= NEW_FORMAT:
        return f"{NSE}/fo/BhavCopy_NSE_FO_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
    month = f"{day:%b}".upper()
    return f"{NSE}/historical/DERIVATIVES/{day:%Y}/{month}/fo{day:%d}{month}{day:%Y}bhav.csv.zip"


def options(out: Path) -> None:
    """NIFTY and BANKNIFTY rows only, in the file's own columns. A day without a file was not a trading day."""
    out.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update(BROWSER)
    closed = out.parent / "no_file.txt"
    known = set(closed.read_text().split()) if closed.exists() else set()
    for day in reversed([d.date() for d in pd.date_range(FIRST, LAST)]):
        path = out / f"{day}.pkl"
        if path.exists() or str(day) in known:
            continue
        reply = get(session, address(day), fine=(200, 404))
        if reply.status_code == 404:
            with closed.open("a") as file:
                file.write(f"{day}\n")
        else:
            with zipfile.ZipFile(io.BytesIO(reply.content)) as archive:
                table = pd.read_csv(archive.open(archive.namelist()[0]), low_memory=False, skipinitialspace=True)
            if day >= NEW_FORMAT:
                table = table[(table["FinInstrmTp"] == "IDO") & table["TckrSymb"].isin(DAILY)][KEEP_NEW]
            else:
                table = table[(table["INSTRUMENT"].str.strip() == "OPTIDX") & table["SYMBOL"].str.strip().isin(DAILY)]
            table.reset_index(drop=True).to_pickle(path)
        time.sleep(0.6)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    {"prices": prices, "options": options}[sys.argv[2]](folder / sys.argv[2].replace("options", "bhav"))
