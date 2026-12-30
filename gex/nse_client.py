"""Reads option chains, lot sizes and holidays from the NSE website.

The older /api/option-chain-indices endpoint now returns 404. NSE's own option chain
page uses /api/option-chain-contract-info (list of expiries) and /api/option-chain-v3
(one expiry per call), so this module does too.
"""

from __future__ import annotations

import csv
import io
import random
import time
from datetime import date, datetime

import pandas as pd
import requests

from .chain import LEG_COLUMNS, ChainSnapshot
from .clock import IST, parse_expiry
from .config import Config

HOME = "https://www.nseindia.com"
CHAIN_PAGE = f"{HOME}/option-chain"
LOT_SIZE_URL = "https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv"
BHAVCOPY_URL = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{:%Y%m%d}_F_0000.csv.zip"
PARTICIPANT_URL = "https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_{:%d%m%Y}.csv"

PAGE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
}
API_HEADERS = {"Accept": "application/json,text/plain,*/*", "Referer": CHAIN_PAGE}


class NSEError(RuntimeError):
    """NSE could not be reached, refused the request, or sent unusable data."""


class NotFound(NSEError):
    """The address does not exist: NSE moved it, or there is no file for that day."""


class NoContracts(NSEError):
    """NSE answered, but with no contracts for the expiry. A newly listed one is like this until it trades."""


class NSEClient:
    def __init__(self, config: Config, sleep=time.sleep, session_factory=requests.Session):
        self.config = config
        self._sleep = sleep
        self._session_factory = session_factory
        self._session: requests.Session | None = None

    # -- HTTP ---------------------------------------------------------------

    def _open_session(self) -> requests.Session:
        """Start a session and collect cookies from the homepage and chain page."""
        session = self._session_factory()
        session.headers.update(PAGE_HEADERS)
        for url in (HOME, CHAIN_PAGE):
            session.get(url, timeout=self.config.timeout_seconds)
        return session

    def _get(self, url: str, params: dict | None = None, want: str = "json"):
        """`want` is "json", "text" or "content" (bytes)."""
        problem = "no attempt made"
        for attempt in range(self.config.max_attempts):
            if attempt:
                wait = self.config.backoff_seconds * 2 ** (attempt - 1)
                self._sleep(wait + random.uniform(0, wait / 4))
            try:
                if self._session is None:
                    self._session = self._open_session()
                response = self._session.get(
                    url, params=params, headers=API_HEADERS, timeout=self.config.timeout_seconds
                )
                if response.status_code == 404:
                    raise NotFound(f"{url} returned 404. NSE may have moved this endpoint.")
                if response.status_code == 200:
                    if want != "json":
                        return getattr(response, want)
                    payload = response.json()
                    if payload:
                        return payload
                    problem = "empty reply"  # NSE's usual sign of stale cookies
                else:
                    problem = f"HTTP {response.status_code}"
            except (requests.RequestException, ValueError) as error:
                problem = f"{type(error).__name__}: {error}"
            self._session = None  # fresh cookies for the next attempt
        raise NSEError(f"{url} failed after {self.config.max_attempts} attempts ({problem})")

    # -- Option chain -------------------------------------------------------

    def expiries(self, symbol: str) -> list[date]:
        info = self._get(f"{HOME}/api/option-chain-contract-info", {"symbol": symbol})
        found = sorted(parse_expiry(text) for text in info.get("expiryDates", []))
        if not found:
            raise NSEError(f"NSE listed no expiries for {symbol}")
        return found

    def chain(self, symbol: str, expiries: list[date]) -> ChainSnapshot:
        """Every expiry asked for, together. One that has no contracts yet is left out, with a note."""
        frames, empty, spot, asof = [], [], None, None
        for index, expiry in enumerate(expiries):
            if index:
                self._sleep(self.config.pause_seconds)
            payload = self._get(
                f"{HOME}/api/option-chain-v3",
                {"type": "Indices", "symbol": symbol, "expiry": expiry.strftime("%d-%b-%Y")},
            )
            try:
                legs, this_spot, this_asof = parse_chain(payload, expiry)
            except NoContracts:
                empty.append(expiry)
                continue
            frames.append(legs)
            if asof is None or this_asof >= asof:
                spot, asof = this_spot, this_asof
        if not frames:
            raise NoContracts(f"NSE sent no contracts for {symbol} {dates_text(empty)}")
        legs = pd.concat(frames, ignore_index=True)
        if legs.empty or legs["oi"].sum() <= 0:
            raise NSEError(f"NSE returned no open interest for {symbol}")
        notes = [f"NSE has no contracts yet for {dates_text(empty)}."] if empty else []
        return ChainSnapshot(symbol, spot, asof, legs, source="NSE website", notes=notes)

    # -- Reference data -----------------------------------------------------

    def lot_sizes(self) -> dict[str, dict[str, int]]:
        return parse_lot_sizes(self._get(LOT_SIZE_URL, want="text"))

    def participant_oi(self, day: date) -> str:
        return self._get(PARTICIPANT_URL.format(day), want="text")

    def bhavcopy(self, day: date) -> bytes:
        """The zipped end-of-day file for every futures and options contract."""
        return self._get(BHAVCOPY_URL.format(day), want="content")

    def holidays(self) -> list[date]:
        payload = self._get(f"{HOME}/api/holiday-master", {"type": "trading"})
        return [parse_expiry(row["tradingDate"]) for row in payload.get("FO", [])]


def parse_chain(payload: dict, expiry: date) -> tuple[pd.DataFrame, float, datetime]:
    records = payload.get("records") or {}
    if records.get("data") == []:  # NSE lists a new expiry before it has any contracts to show
        raise NoContracts(f"NSE sent no contracts for {expiry:%d-%b-%Y}")
    spot = float(records.get("underlyingValue") or 0)
    if spot <= 0 or not records.get("timestamp"):
        raise NSEError("NSE's reply had no spot price or timestamp")
    asof = datetime.strptime(records["timestamp"], "%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
    rows = []
    for row in records.get("data", []):
        for side in ("CE", "PE"):
            leg = row.get(side)
            if not leg or not leg.get("expiryDate"):
                continue  # NSE pads strikes that have no contract with a zeroed leg
            if parse_expiry(leg["expiryDate"]) != expiry:
                raise NSEError(f"NSE sent {leg['expiryDate']} contracts when asked for {expiry:%d-%b-%Y}")
            rows.append(
                (
                    expiry,
                    float(row["strikePrice"]),
                    side,
                    float(leg.get("openInterest") or 0),
                    float(leg.get("changeinOpenInterest") or 0),
                    float(leg.get("totalTradedVolume") or 0),
                    float(leg.get("lastPrice") or 0),
                    float(leg.get("impliedVolatility") or 0),
                )
            )
    return pd.DataFrame(rows, columns=LEG_COLUMNS), spot, asof


def dates_text(expiries: list[date]) -> str:
    return ", ".join(f"{expiry:%d-%b-%Y}" for expiry in expiries)


def parse_lot_sizes(text: str) -> dict[str, dict[str, int]]:
    """{'NIFTY': {'DEC-26': 65, ...}, ...}: lot size by contract month."""
    rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text)) if row]
    if not rows or rows[0][1].upper() != "SYMBOL":
        raise NSEError("NSE's lot size file is not in the expected layout")
    months = rows[0][2:]
    return {
        row[1]: {m: int(v) for m, v in zip(months, row[2:]) if m and v.isdigit()}
        for row in rows[1:]
        if len(row) > 2 and row[1]
    }
